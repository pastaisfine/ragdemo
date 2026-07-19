import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from conversation import (
    ConversationCapacityError,
    ConversationOrchestrator,
    ConversationRegistry,
    End,
    GeminiIntakeExtractionService,
    IntakeExtraction,
    IntakeExtractionSource,
    IntakeField,
    InvalidConversationState,
    Language,
    Listen,
    RetrievalResult,
    Speak,
)
from persistence import ActionStatus, ConflictError, InMemoryIncidentRepository


CONSENT_ACCEPTED_AT = datetime(2026, 7, 17, tzinfo=UTC)


def registry_create_kwargs() -> dict:
    return {
        "consent_version": "training-v1",
        "consent_accepted_at": CONSENT_ACCEPTED_AT,
    }


def strong(sop_id: str, query: str = "query") -> RetrievalResult:
    return RetrievalResult(
        query=query,
        strong=True,
        confidence="strong",
        reason="deterministic test",
        reason_code="test_strong",
        sop_id=sop_id,
    )


def weak(query: str = "query") -> RetrievalResult:
    return RetrievalResult(
        query=query,
        strong=False,
        confidence="weak",
        reason="deterministic test",
        reason_code="test_weak",
    )


@dataclass
class ControlledRetrievalService:
    calls: list[tuple[str, str]] = field(default_factory=list)
    pending: asyncio.Queue[asyncio.Future[RetrievalResult]] = field(
        default_factory=asyncio.Queue
    )

    async def retrieve(self, query: str, *, request_id: str) -> RetrievalResult:
        self.calls.append((query, request_id))
        future = asyncio.get_running_loop().create_future()
        await self.pending.put(future)
        return await future

    async def resolve(self, result: RetrievalResult) -> None:
        future = await self.pending.get()
        future.set_result(result)
        await asyncio.sleep(0)
        await asyncio.sleep(0)


@dataclass
class FakeIntakeExtractor:
    results: list[IntakeExtraction]
    calls: list[tuple[IntakeField, str]] = field(default_factory=list)

    async def extract(
        self, intake_field: IntakeField, finalized_stt: str
    ) -> IntakeExtraction:
        self.calls.append((intake_field, finalized_stt))
        return self.results.pop(0)


@dataclass
class ScriptedStructuredModel:
    outcomes: list[object]
    calls: list[object] = field(default_factory=list)

    async def ainvoke(self, prompt):
        self.calls.append(prompt)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


async def make_runtime(
    timeout: float = 1.0,
    *,
    extractor=None,
    language: Language = Language.ENGLISH,
):
    repository = InMemoryIncidentRepository()
    incident = await repository.create_incident(
        language=language.value,
        consent_version="training-v1",
        consent_accepted_at=CONSENT_ACCEPTED_AT,
    )
    retrieval = ControlledRetrievalService()
    runtime = ConversationOrchestrator(
        incident.id,
        repository,
        retrieval,
        intake_extraction_service=extractor,
        language=language,
        retrieval_timeout_seconds=timeout,
    )
    await runtime.start()
    return repository, retrieval, runtime


async def expect_speak(runtime, template: str) -> Speak:
    command = await asyncio.wait_for(runtime.next_outbound_command(), timeout=1)
    assert isinstance(command, Speak)
    assert command.template == template
    return command


async def drain_and_expect_listen(runtime, command: Speak) -> Listen:
    assert await runtime.playback_drained(command.playback_id)
    outbound = await asyncio.wait_for(runtime.next_outbound_command(), timeout=1)
    assert isinstance(outbound, Listen)
    return outbound


async def begin_emergency(runtime, text: str, turn_id: str = "emergency") -> Speak:
    greeting = await expect_speak(runtime, "system.training_greeting")
    await drain_and_expect_listen(runtime, greeting)
    assert await runtime.submit_finalized_stt(turn_id, text)
    return await expect_speak(runtime, "intake.caller_name")


async def submit_intake(runtime, prompt: Speak, turn_id: str, value: str) -> Speak:
    await drain_and_expect_listen(runtime, prompt)
    assert await runtime.submit_final_stt(turn_id, value)
    return await asyncio.wait_for(runtime.next_outbound_command(), timeout=1)


@pytest.mark.asyncio
async def test_serial_sequence_stale_drain_duplicate_final_and_pending_wait():
    repository, retrieval, runtime = await make_runtime()
    greeting = await expect_speak(runtime, "system.training_greeting")
    assert not await runtime.playback_drained("stale-playback")
    actions = await repository.list_actions(runtime.incident_id)
    assert actions[0].status is ActionStatus.RESERVED

    await drain_and_expect_listen(runtime, greeting)
    initial = "  Chest pain at home  "
    assert await runtime.submit_final_stt("first", initial)
    assert not await runtime.submit_final_stt("first", initial)
    name = await expect_speak(runtime, "intake.caller_name")
    location = await submit_intake(runtime, name, "name", "  Aisyah  ")
    assert location.template == "intake.exact_location"
    callback = await submit_intake(runtime, location, "location", "Lot 7")
    assert callback.template == "intake.callback_number"
    wait = await submit_intake(runtime, callback, "callback", "  0123  ")
    assert wait.template == "system.wait_for_rag"

    incident = await repository.get_incident(runtime.incident_id)
    assert incident.caller_reported_name == "  Aisyah  "
    assert incident.caller_reported_callback == "  0123  "
    assert (await runtime.snapshot()).initial_emergency_statement == initial

    await retrieval.resolve(strong("MED-003-CHEST-PAIN", initial))
    assert await runtime.playback_drained(wait.playback_id)

    # Universal SOP now walks its authored steps before the wrap-up.
    step1 = await expect_speak(runtime, "med003.step1")
    await runtime.playback_drained(step1.playback_id)
    step2 = await expect_speak(runtime, "med003.step2")
    await runtime.playback_drained(step2.playback_id)
    step3 = await expect_speak(runtime, "med003.step3")
    await runtime.playback_drained(step3.playback_id)

    terminal = await expect_speak(runtime, "terminal.simulated_agency_assignment")
    assert terminal.terminal
    assert "ambulance" in terminal.text
    assert await runtime.playback_drained(terminal.playback_id)
    end = await runtime.next_outbound_command()
    assert end == End(reason="assignment_complete")
    turns = await repository.list_final_turns(runtime.incident_id)
    assert [turn.role for turn in turns].count("caller") == 4
    assert [turn.role for turn in turns].count("agent") == 9
    await runtime.close()


@pytest.mark.asyncio
async def test_missing_name_continues_but_missing_location_fails_closed():
    _, retrieval, runtime = await make_runtime()
    name = await begin_emergency(runtime, "There is a chest injury")
    retry = await submit_intake(runtime, name, "name-1", "")
    assert retry.template == "intake.caller_name.retry"
    location = await submit_intake(runtime, retry, "name-2", "  ")
    assert location.template == "intake.exact_location"
    retry_location = await submit_intake(runtime, location, "loc-1", "")
    assert retry_location.template == "intake.exact_location.retry"
    blocked = await submit_intake(runtime, retry_location, "loc-2", "")
    assert blocked.template == "intake.blocked"
    assert blocked.terminal
    await runtime.playback_drained(blocked.playback_id)
    assert await runtime.next_outbound_command() == End(reason="required_intake_missing")
    await runtime.close()

    # Ensure cancellation does not leave the controlled fake with a live task.
    assert len(retrieval.calls) == 1


@pytest.mark.asyncio
async def test_extractor_only_receives_name_and_callback_and_persists_extracted_values():
    extractor = FakeIntakeExtractor(
        results=[
            IntakeExtraction(value="Aisyah", source=IntakeExtractionSource.GEMINI),
            IntakeExtraction(value="+6012345", source=IntakeExtractionSource.GEMINI),
        ]
    )
    repository = InMemoryIncidentRepository()
    retrieval = ControlledRetrievalService()
    registry = ConversationRegistry(
        repository,
        retrieval,
        intake_extraction_service=extractor,
    )
    runtime = await registry.create(**registry_create_kwargs())
    name = await begin_emergency(runtime, "There is smoke in the kitchen")
    location = await submit_intake(
        runtime, name, "name", "Hello, my name is Aisyah"
    )
    raw_location = "  Unit 7, Jalan Ampang\r\n"
    callback = await submit_intake(
        runtime, location, "location", raw_location
    )
    await submit_intake(
        runtime, callback, "callback", "Call me back on plus six zero one two three four five"
    )

    assert extractor.calls == [
        (IntakeField.CALLER_NAME, "Hello, my name is Aisyah"),
        (
            IntakeField.CALLBACK_NUMBER,
            "Call me back on plus six zero one two three four five",
        ),
    ]
    snapshot = await runtime.snapshot()
    assert snapshot.intake.caller_name.raw == "Aisyah"
    assert snapshot.intake.exact_location.raw == raw_location
    assert snapshot.intake.callback_number.raw == "+6012345"
    incident = await repository.get_incident(runtime.incident_id)
    assert incident.caller_reported_name == "Aisyah"
    assert incident.caller_reported_location == raw_location
    assert incident.caller_reported_callback == "+6012345"
    await registry.close()


@pytest.mark.asyncio
async def test_missing_extracted_value_uses_existing_intake_retry():
    extractor = FakeIntakeExtractor(
        results=[
            IntakeExtraction(value=None, source=IntakeExtractionSource.GEMINI),
            IntakeExtraction(value="Noor", source=IntakeExtractionSource.GEMINI),
        ]
    )
    _, _, runtime = await make_runtime(extractor=extractor)
    name = await begin_emergency(runtime, "A person has fallen")
    retry = await submit_intake(runtime, name, "name-1", "I need help")
    assert retry.template == "intake.caller_name.retry"
    location = await submit_intake(runtime, retry, "name-2", "My name is Noor")
    assert location.template == "intake.exact_location"
    assert extractor.calls == [
        (IntakeField.CALLER_NAME, "I need help"),
        (IntakeField.CALLER_NAME, "My name is Noor"),
    ]
    await runtime.close()


@pytest.mark.asyncio
async def test_deterministic_callback_avoids_gemini_round_trip():
    structured_model = ScriptedStructuredModel(
        outcomes=[RuntimeError("provider unavailable"), ValueError("invalid output")]
    )
    service = GeminiIntakeExtractionService(structured_model=structured_model)

    result = await service.extract(
        IntakeField.CALLBACK_NUMBER, "Call me on 012-345 6789"
    )

    assert len(structured_model.calls) == 0
    assert result == IntakeExtraction(
        value="Call me on 012-345 6789",
        source=IntakeExtractionSource.DETERMINISTIC,
    )


@pytest.mark.asyncio
async def test_gemini_extraction_returns_structured_value_after_one_retry():
    structured_model = ScriptedStructuredModel(
        outcomes=[RuntimeError("transient"), {"value": "Aisyah"}]
    )
    service = GeminiIntakeExtractionService(structured_model=structured_model)

    result = await service.extract(
        IntakeField.CALLER_NAME, "The caller provided an identity earlier"
    )

    assert len(structured_model.calls) == 2
    assert result == IntakeExtraction(
        value="Aisyah",
        source=IntakeExtractionSource.GEMINI,
    )


@pytest.mark.asyncio
async def test_deterministic_name_avoids_gemini_round_trip():
    structured_model = ScriptedStructuredModel(
        outcomes=[RuntimeError("must not be called")]
    )
    service = GeminiIntakeExtractionService(structured_model=structured_model)

    result = await service.extract(IntakeField.CALLER_NAME, "My name is Aisyah")

    assert structured_model.calls == []
    assert result == IntakeExtraction(
        value="Aisyah",
        source=IntakeExtractionSource.DETERMINISTIC,
    )


@pytest.mark.asyncio
async def test_weak_attempt_asks_once_and_retry_uses_initial_plus_clarification():
    _, retrieval, runtime = await make_runtime()
    initial = "Someone fell and I cannot tell what happened"
    name = await begin_emergency(runtime, initial)
    await retrieval.resolve(weak(initial))
    location = await submit_intake(runtime, name, "name", "Noor")
    callback = await submit_intake(runtime, location, "location", "Jalan 4")
    clarification = await submit_intake(runtime, callback, "callback", "0199")
    assert clarification.template == "system.retrieval_clarification"
    await drain_and_expect_listen(runtime, clarification)

    detail = "There is heavy smoke"
    await runtime.submit_final_stt("clarification", detail)
    wait = await expect_speak(runtime, "system.wait_for_rag")
    await retrieval.resolve(weak(f"{initial} {detail}"))
    assert retrieval.calls[1][0] == f"{initial} {detail}"
    await runtime.playback_drained(wait.playback_id)
    failure = await expect_speak(runtime, "system.provider_failure")
    assert failure.terminal
    await runtime.playback_drained(failure.playback_id)
    assert await runtime.next_outbound_command() == End(reason="retrieval_weak")
    await runtime.close()


@pytest.mark.asyncio
async def test_wait_prompt_is_reset_for_each_retrieval_attempt():
    _, retrieval, runtime = await make_runtime()
    initial = "Someone fell and I cannot tell what happened"
    name = await begin_emergency(runtime, initial)
    location = await submit_intake(runtime, name, "name", "Noor")
    callback = await submit_intake(runtime, location, "location", "Jalan 4")
    first_wait = await submit_intake(runtime, callback, "callback", "0199")
    assert first_wait.template == "system.wait_for_rag"

    await retrieval.resolve(weak(initial))
    await runtime.playback_drained(first_wait.playback_id)
    clarification = await expect_speak(runtime, "system.retrieval_clarification")
    await drain_and_expect_listen(runtime, clarification)
    await runtime.submit_final_stt("clarification", "There is heavy smoke")

    second_wait = await expect_speak(runtime, "system.wait_for_rag")
    assert second_wait.playback_id != first_wait.playback_id
    await runtime.caller_end()
    await runtime.close()


@pytest.mark.asyncio
async def test_fire_lock_preempts_and_replays_intake_prompt_before_resuming():
    _, retrieval, runtime = await make_runtime()
    name = await begin_emergency(runtime, "Smoke everywhere and we are trapped")
    await retrieval.resolve(strong("FIR-001-BUILDING-FIRE"))

    assert await runtime.playback_drained(name.playback_id)
    fire = await expect_speak(runtime, "fire.trapped")
    await runtime.playback_drained(fire.playback_id)
    resumed_name = await expect_speak(runtime, "intake.caller_name")
    location = await submit_intake(runtime, resumed_name, "name", "Adam")
    callback = await submit_intake(runtime, location, "location", "Block C")
    # After intake completes, the remaining branch step is spoken, then wrap-up.
    smoke = await submit_intake(runtime, callback, "callback", "011")
    assert smoke.template == "fire.smoke"
    await runtime.playback_drained(smoke.playback_id)
    terminal = await expect_speak(runtime, "terminal.simulated_agency_assignment")
    assert "fire and rescue" in terminal.text
    await runtime.playback_drained(terminal.playback_id)
    assert isinstance(await runtime.next_outbound_command(), End)
    await runtime.close()


@pytest.mark.asyncio
async def test_road_lock_replayed_name_prompt_waits_for_caller_turn():
    _, retrieval, runtime = await make_runtime()
    name = await begin_emergency(
        runtime, "There is a car accident and the driver is unconscious"
    )
    await retrieval.resolve(strong("TRA-001-ROAD-TRAFFIC-COLLISION"))

    assert await runtime.playback_drained(name.playback_id)
    safety = await expect_speak(runtime, "road.casualty_movement")
    await runtime.playback_drained(safety.playback_id)
    resumed_name = await expect_speak(runtime, "intake.caller_name")

    await drain_and_expect_listen(runtime, resumed_name)
    assert await runtime.submit_final_stt("name", "Adam")
    location = await expect_speak(runtime, "intake.exact_location")
    assert location.template == "intake.exact_location"
    await runtime.close()


@pytest.mark.asyncio
async def test_cardiac_waits_for_intake_then_runs_ordered_steps_and_yes_terminal():
    _, retrieval, runtime = await make_runtime()
    name = await begin_emergency(runtime, "My father collapsed and is not breathing")
    await retrieval.resolve(strong("MED-CARDIAC-ARREST-001"))
    location = await submit_intake(runtime, name, "name", "Mira")
    callback = await submit_intake(runtime, location, "location", "House 8")
    command = await submit_intake(runtime, callback, "callback", "012")

    expected = [
        "cardiac.check_response",
        "cardiac.check_breathing",
        "cardiac.use_speakerphone",
        "cardiac.place_flat",
        "cardiac.position_hands",
        "cardiac.start_compressions",
        "cardiac.compressions_started",
    ]
    for index, template in enumerate(expected):
        assert command.template == template
        if template in {"cardiac.check_response", "cardiac.check_breathing"}:
            await drain_and_expect_listen(runtime, command)
            await runtime.submit_final_stt(f"policy-{index}", "No")
            command = await runtime.next_outbound_command()
        elif template == "cardiac.compressions_started":
            await drain_and_expect_listen(runtime, command)
            await runtime.submit_final_stt("compressions", "Yes, started")
            command = await runtime.next_outbound_command()
        else:
            await runtime.playback_drained(command.playback_id)
            command = await runtime.next_outbound_command()

    assert command.template == "terminal.simulated_agency_assignment"
    await runtime.playback_drained(command.playback_id)
    assert await runtime.next_outbound_command() == End(reason="assignment_complete")
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("language", "negative", "affirmative", "affirmative_question"),
    [
        (Language.ENGLISH, "No", "Yes", "response"),
        (Language.MALAY, "Tidak", "Ya", "response"),
        (Language.ENGLISH, "No", "Yes, normally", "breathing"),
        (Language.MALAY, "Tidak", "Ya, normal", "breathing"),
    ],
)
async def test_cardiac_affirmative_response_or_normal_breathing_ends_before_cpr(
    language, negative, affirmative, affirmative_question
):
    _, retrieval, runtime = await make_runtime(language=language)
    name = await begin_emergency(runtime, "Person collapsed and is not breathing")
    await retrieval.resolve(strong("MED-CARDIAC-ARREST-001"))
    location = await submit_intake(runtime, name, "name", "Mira")
    callback = await submit_intake(runtime, location, "location", "House 8")
    command = await submit_intake(runtime, callback, "callback", "012")
    assert command.template == "cardiac.check_response"
    await drain_and_expect_listen(runtime, command)

    if affirmative_question == "response":
        answer = affirmative
    else:
        answer = negative
    await runtime.submit_final_stt("response-answer", answer)
    command = await runtime.next_outbound_command()

    if affirmative_question == "breathing":
        assert command.template == "cardiac.check_breathing"
        await drain_and_expect_listen(runtime, command)
        await runtime.submit_final_stt("breathing-answer", affirmative)
        command = await runtime.next_outbound_command()

    assert command.template == "terminal.simulated_agency_assignment"
    assert command.terminal is True
    await runtime.playback_drained(command.playback_id)
    assert await runtime.next_outbound_command() == End(reason="assignment_complete")
    await runtime.close()


@pytest.mark.asyncio
async def test_kill_during_retrieval_rejects_late_input_and_result():
    repository, retrieval, runtime = await make_runtime()
    await begin_emergency(runtime, "A person is unconscious")
    snapshot = await runtime.dispatcher_kill()
    assert snapshot.state.value == "killed"
    assert await runtime.next_outbound_command() == End(reason="dispatcher_killed")
    with pytest.raises(InvalidConversationState):
        await runtime.submit_final_stt("late", "late result")

    # The service future is cancelled by the runtime; no SOP can be locked afterward.
    await asyncio.sleep(0)
    incident = await repository.get_incident(runtime.incident_id)
    assert incident.status.value == "killed"
    assert incident.closure_reason == "dispatcher_killed"
    assert incident.sop_id is None
    assert len(retrieval.calls) == 1
    await runtime.close()

    caller_repository, _, caller_runtime = await make_runtime()
    await begin_emergency(caller_runtime, "There is a road collision")
    await caller_runtime.caller_end()
    assert await caller_runtime.next_outbound_command() == End(reason="caller_ended")
    with pytest.raises(InvalidConversationState):
        await caller_runtime.submit_final_stt("late-caller", "late")
    caller_incident = await caller_repository.get_incident(caller_runtime.incident_id)
    assert caller_incident.closure_reason == "caller_ended"
    await caller_runtime.close()


@pytest.mark.asyncio
async def test_orchestrator_retries_terminal_cas_conflict_and_reconciles_state():
    repository, _, runtime = await make_runtime()
    await begin_emergency(runtime, "A person is unconscious")
    original_kill = repository.kill_incident
    calls = 0

    async def conflict_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConflictError("concurrent update")
        return await original_kill(*args, **kwargs)

    repository.kill_incident = conflict_once
    snapshot = await runtime.dispatcher_kill()

    assert calls == 2
    assert snapshot.state.value == "killed"
    assert await runtime.next_outbound_command() == End(reason="dispatcher_killed")
    await runtime.close()


@pytest.mark.asyncio
async def test_retrieval_timeout_fails_closed_after_pending_prompt_drains():
    _, _, runtime = await make_runtime(timeout=0.01)
    name = await begin_emergency(runtime, "An unclear emergency is happening")
    await asyncio.sleep(0.02)
    await runtime.playback_drained(name.playback_id)
    failure = await expect_speak(runtime, "system.provider_failure")
    assert failure.terminal
    await runtime.playback_drained(failure.playback_id)
    assert await runtime.next_outbound_command() == End(reason="retrieval_failed")
    await runtime.close()


@pytest.mark.asyncio
async def test_registry_enforces_configurable_maximum_and_releases_terminal_calls():
    repository = InMemoryIncidentRepository()
    retrieval = ControlledRetrievalService()
    registry = ConversationRegistry(repository, retrieval, max_active=2)
    first = await registry.create(**registry_create_kwargs())
    second = await registry.create(**registry_create_kwargs())
    assert await registry.active_count() == 2
    with pytest.raises(ConversationCapacityError):
        await registry.create(**registry_create_kwargs())
    with pytest.raises(ValueError):
        ConversationRegistry(repository, retrieval, max_active=6)

    await first.caller_end()
    assert await registry.active_count() == 1
    third = await registry.create(**registry_create_kwargs())
    assert await registry.active_count() == 2
    await registry.close()
    assert await registry.active_count() == 0
    assert second is not third


@pytest.mark.asyncio
async def test_registry_closes_unconnected_runtime_at_connection_deadline():
    repository = InMemoryIncidentRepository()
    registry = ConversationRegistry(
        repository,
        ControlledRetrievalService(),
        max_active=1,
        connection_deadline_seconds=0.01,
    )
    runtime = await registry.create(**registry_create_kwargs())

    await asyncio.sleep(0.03)

    assert await registry.active_count() == 0
    await registry.close()
    incident = await repository.get_incident(runtime.incident_id)
    assert incident.status.value == "closed"
    assert incident.closure_reason == "closed"


@pytest.mark.asyncio
async def test_registry_mark_connected_cancels_connection_deadline():
    repository = InMemoryIncidentRepository()
    registry = ConversationRegistry(
        repository,
        ControlledRetrievalService(),
        connection_deadline_seconds=0.01,
    )
    runtime = await registry.create(**registry_create_kwargs())

    assert await registry.mark_connected(runtime.incident_id) is runtime
    await asyncio.sleep(0.03)

    assert await registry.active_count() == 1
    await registry.close()


@pytest.mark.asyncio
async def test_choking_walks_steps_and_logs_critical_age_answer_as_event():
    repository, retrieval, runtime = await make_runtime()
    name = await begin_emergency(runtime, "My friend is choking on food")
    await retrieval.resolve(strong("MED-005-CHOKING"))

    assert await runtime.playback_drained(name.playback_id)
    step1 = await expect_speak(runtime, "med005.step1")
    await runtime.playback_drained(step1.playback_id)

    # Critical question pauses for one answer, logged but not branching speech.
    question = await expect_speak(runtime, "med005.question_age")
    await drain_and_expect_listen(runtime, question)
    assert await runtime.submit_final_stt("age", "an adult")
    step2 = await expect_speak(runtime, "med005.step2")
    await runtime.playback_drained(step2.playback_id)
    step3 = await expect_speak(runtime, "med005.step3")
    await runtime.playback_drained(step3.playback_id)
    step4 = await expect_speak(runtime, "med005.step4")
    await runtime.playback_drained(step4.playback_id)

    terminal = await expect_speak(runtime, "terminal.simulated_agency_assignment")
    assert terminal.terminal
    assert await runtime.playback_drained(terminal.playback_id)
    assert isinstance(await runtime.next_outbound_command(), End)

    events = await repository.list_events(runtime.incident_id)
    answered = [
        event
        for event in events
        if event.event_type == "conversation.critical_question.answered"
    ]
    assert len(answered) == 1
    assert answered[0].data["question"] == "med005.question_age"
    assert "adult" in answered[0].data["answer"]
    await runtime.close()
