from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping
from uuid import UUID

from conversation.intake import advance_intake
from conversation.intake_extraction import (
    DeterministicIntakeExtractionService,
    IntakeExtraction,
    IntakeExtractionService,
    IntakeExtractionSource,
)
from conversation.models import IntakeField, IntakeState, IntakeStatus, Language
from conversation.retrieval import RetrievalResult, RetrievalService
from location.agent import (
    CorrectionStatus,
    LocationAgent,
    LocationCandidate,
    LocationMatchStatus,
    LocationResolutionError,
    LocationResult,
)
from observability import log_event
from conversation.runtime_models import (
    ConversationSnapshot,
    End,
    Listen,
    OutboundCommand,
    RetrievalState,
    RuntimeState,
    Speak,
)
from conversation.templates import get_template
from conversation.wording import DeterministicWordingService, WordingService
from persistence.models import IncidentStatus
from persistence.repository import ConflictError, IncidentRepository
from policies import PolicyCursor, get_policy, next_policy_template


class ConversationRuntimeError(RuntimeError):
    pass


class InvalidConversationState(ConversationRuntimeError):
    pass


class DuplicateFinalConflict(ConflictError):
    pass


TerminalCallback = Callable[[UUID], Awaitable[None] | None]


@dataclass(slots=True)
class _Event:
    kind: str
    data: dict[str, Any]
    response: asyncio.Future[Any] | None = None
    enqueued_at: float = field(default_factory=time.monotonic)


class ConversationOrchestrator:
    """Owns all mutable conversation state on one serialized asyncio queue."""

    _FIRE_SOP = "FIR-001-BUILDING-FIRE"
    _ROAD_SOP = "TRA-001-ROAD-TRAFFIC-COLLISION"
    _CARDIAC_SOP = "MED-CARDIAC-ARREST-001"

    _CRITICAL_QUESTION_TEMPLATES = frozenset(
        {
            "med005.question_age",
            "med006.question_severity",
            "med011.question_severity",
        }
    )

    def __init__(
        self,
        incident_id: UUID,
        repository: IncidentRepository,
        retrieval_service: RetrievalService,
        *,
        intake_extraction_service: IntakeExtractionService | None = None,
        wording_service: WordingService | None = None,
        language: Language = Language.ENGLISH,
        retrieval_timeout_seconds: float = 10.0,
        location_agent: LocationAgent | None = None,
        on_terminal: TerminalCallback | None = None,
    ) -> None:
        if retrieval_timeout_seconds <= 0:
            raise ValueError("retrieval_timeout_seconds must be positive")
        self.incident_id = incident_id
        self._repository = repository
        self._retrieval_service = retrieval_service
        self._intake_extraction = (
            intake_extraction_service or DeterministicIntakeExtractionService()
        )
        self._location_agent = location_agent
        self._wording = wording_service or DeterministicWordingService()
        self._language = language
        self._retrieval_timeout = retrieval_timeout_seconds
        self._on_terminal = on_terminal

        self._events: asyncio.Queue[_Event] = asyncio.Queue()
        self._outbound: asyncio.Queue[OutboundCommand] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._retrieval_task: asyncio.Task[None] | None = None
        self._location_task: asyncio.Task[None] | None = None
        self._worker_closing = False

        self._state = RuntimeState.NEW
        self._incident_version = 0
        self._intake = IntakeState(language=language)
        self._initial_statement: str | None = None
        self._caller_finals: dict[str, str] = {}
        self._retrieval_state = RetrievalState.IDLE
        self._retrieval_attempts = 0
        self._locked_sop_id: str | None = None
        self._policy_cursor: PolicyCursor | None = None
        self._policy_waiting_template: str | None = None
        self._resume_intake_template: str | None = None
        self._intake_policy_preemption_used = False
        self._wait_emitted = False

        self._speak_counter = 0
        self._pending_speak: Speak | None = None
        self._last_agent_text = ""
        self._after_drain: str | None = None
        self._listening_epoch = 0
        self._accepting_input = False
        self._expected_input: str | None = None
        self._terminal_reason: str | None = None
        self._terminal_notified = False
        self._location_attempts = 0
        self._pending_location_result: LocationResult | None = None
        self._location_dialog_active = False
        self._location_confirmed = False

    async def start(self) -> ConversationSnapshot:
        self._ensure_worker()
        return await self._request("start")

    async def submit_finalized_stt(
        self,
        turn_id: str,
        text: str,
        *,
        partial_transcripts: tuple[str, ...] = (),
    ) -> bool:
        return await self._request(
            "final_stt",
            turn_id=turn_id,
            text=text,
            partial_transcripts=partial_transcripts,
        )

    async def submit_final_stt(self, turn_id: str, text: str) -> bool:
        return await self.submit_finalized_stt(turn_id, text)

    async def playback_drained(self, playback_id: str) -> bool:
        return await self._request("playback_drained", playback_id=playback_id)

    async def submit_playback_drained(self, playback_id: str) -> bool:
        return await self.playback_drained(playback_id)

    async def caller_end(self) -> ConversationSnapshot:
        return await self._request("terminate", killed=False, reason="caller_ended")

    async def dispatcher_kill(self) -> ConversationSnapshot:
        return await self._request("terminate", killed=True, reason="dispatcher_killed")

    async def dispatcher_confirm_location(
        self, candidate: LocationCandidate, normalized_text: str
    ) -> None:
        await self._request(
            "dispatcher_location",
            candidate=candidate,
            normalized_text=normalized_text,
        )

    async def next_outbound_command(self) -> OutboundCommand:
        return await self._outbound.get()

    async def snapshot(self) -> ConversationSnapshot:
        if self._worker is None and self._worker_closing:
            return self._snapshot()
        return await self._request("snapshot")

    async def close(self) -> None:
        if self._worker is None:
            self._worker_closing = True
            return
        if self._state in {RuntimeState.NEW, RuntimeState.ACTIVE}:
            await self._request("terminate", killed=False, reason="closed")
        await self._request("shutdown")
        worker = self._worker
        if worker is not None:
            await worker
        self._worker = None
        self._worker_closing = True

    def _ensure_worker(self) -> None:
        if self._worker_closing:
            raise InvalidConversationState("conversation runtime is closed")
        if self._worker is None:
            self._worker = asyncio.create_task(
                self._run(), name=f"conversation:{self.incident_id}"
            )

    async def _request(self, kind: str, **data: Any) -> Any:
        self._ensure_worker()
        loop = asyncio.get_running_loop()
        response: asyncio.Future[Any] = loop.create_future()
        await self._events.put(_Event(kind, data, response))
        return await response

    async def _run(self) -> None:
        while True:
            event = await self._events.get()
            queue_ms = round((time.monotonic() - event.enqueued_at) * 1000, 2)
            started = time.monotonic()
            try:
                result = await self._handle(event)
            except Exception as exc:
                if event.response is not None and not event.response.done():
                    event.response.set_exception(exc)
            else:
                if event.response is not None and not event.response.done():
                    event.response.set_result(result)
            log_event(
                "conversation_event_processed",
                incident_id=str(self.incident_id),
                event_kind=event.kind,
                queue_ms=queue_ms,
                handler_ms=round((time.monotonic() - started) * 1000, 2),
                event_queue_size=self._events.qsize(),
                outbound_queue_size=self._outbound.qsize(),
            )
            if event.kind == "shutdown":
                return

    async def _handle(self, event: _Event) -> Any:
        if event.kind == "start":
            return await self._handle_start()
        if event.kind == "final_stt":
            return await self._handle_final(
                event.data["turn_id"],
                event.data["text"],
                event.data.get("partial_transcripts", ()),
            )
        if event.kind == "playback_drained":
            return await self._handle_drain(event.data["playback_id"])
        if event.kind == "retrieval_result":
            await self._handle_retrieval_result(**event.data)
            return None
        if event.kind == "location_result":
            await self._handle_location_result(**event.data)
            return None
        if event.kind == "dispatcher_location":
            if self._location_task is not None:
                self._location_task.cancel()
                await asyncio.gather(self._location_task, return_exceptions=True)
                self._location_task = None
            self._location_attempts += 1
            self._pending_location_result = None
            await self._confirm_location(
                event.data["candidate"],
                event.data["normalized_text"],
                source="dispatcher",
            )
            return None
        if event.kind == "terminate":
            await self._terminate(**event.data)
            return self._snapshot()
        if event.kind == "snapshot":
            return self._snapshot()
        if event.kind == "shutdown":
            pending_tasks = tuple(
                task
                for task in (self._retrieval_task, self._location_task)
                if task is not None
            )
            for task in pending_tasks:
                task.cancel()
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)
            self._retrieval_task = None
            self._location_task = None
            return None
        raise AssertionError(f"unknown conversation event: {event.kind}")

    async def _handle_start(self) -> ConversationSnapshot:
        if self._state is not RuntimeState.NEW:
            return self._snapshot()
        incident = await self._repository.get_incident(self.incident_id)
        if incident.status is not IncidentStatus.ACTIVE:
            raise InvalidConversationState(f"incident is {incident.status.value}")
        self._incident_version = incident.version
        self._state = RuntimeState.ACTIVE
        await self._repository.append_event(
            self.incident_id, event_type="conversation.started"
        )
        await self._emit_template("system.training_greeting", after="greeting")
        return self._snapshot()

    async def _handle_final(
        self, turn_id: str, text: str, partial_transcripts: tuple[str, ...] = ()
    ) -> bool:
        if not turn_id.strip():
            raise ValueError("turn_id must not be empty")
        existing = self._caller_finals.get(turn_id)
        if existing is not None:
            if existing != text:
                raise DuplicateFinalConflict(
                    "final STT turn id was reused with different text"
                )
            return False
        self._require_active()
        if not self._accepting_input:
            raise InvalidConversationState("conversation is not accepting caller input")

        self._accepting_input = False
        expected = self._expected_input
        self._expected_input = None
        await self._repository.append_final_turn(
            self.incident_id,
            idempotency_key=f"caller:{turn_id}",
            role="caller",
            content=text,
        )
        self._caller_finals[turn_id] = text

        if expected == "emergency":
            self._initial_statement = text
            await self._repository.append_event(
                self.incident_id,
                event_type="conversation.emergency_statement.recorded",
                data={"turn_id": turn_id},
            )
            await self._start_retrieval(text, attempt=1)
            await self._emit_template("intake.caller_name", after="intake")
            return True
        if expected == "intake":
            await self._apply_intake(text, partial_transcripts)
            return True
        if expected == "location_confirmation":
            await self._apply_location_confirmation(text)
            return True
        if expected == "location_repeat":
            await self._apply_location_repeat(text, partial_transcripts)
            return True
        if expected == "clarification":
            await self._repository.append_event(
                self.incident_id,
                event_type="retrieval.clarification.recorded",
                data={"turn_id": turn_id},
            )
            assert self._initial_statement is not None
            await self._start_retrieval(
                f"{self._initial_statement} {text}", attempt=2
            )
            await self._continue_after_intake()
            return True
        if expected == "policy":
            await self._apply_policy_response(text)
            return True
        raise InvalidConversationState("caller input did not match an expected turn")

    async def _apply_intake(
        self, raw_value: str, partial_transcripts: tuple[str, ...] = ()
    ) -> None:
        field = self._intake.current_field
        assert field is not None
        if field is IntakeField.EXACT_LOCATION:
            extraction = IntakeExtraction(
                value=raw_value,
                source=IntakeExtractionSource.RAW,
            )
        else:
            extraction = await self._intake_extraction.extract(field, raw_value)
        transition = advance_intake(self._intake, extraction.value)
        self._intake = transition.state
        event_data: dict[str, Any] = {
            "field": field.value,
            "accepted": transition.accepted,
            "retry": transition.retry,
            "skipped": transition.skipped,
            "source": extraction.source.value,
        }
        await self._repository.append_event(
            self.incident_id,
            event_type="conversation.intake.updated",
            data=event_data,
        )
        if transition.accepted:
            field_names = {
                IntakeField.CALLER_NAME: "caller_reported_name",
                IntakeField.EXACT_LOCATION: "caller_reported_location",
                IntakeField.CALLBACK_NUMBER: "caller_reported_callback",
            }
            incident = await self._repository.patch_caller_reported(
                self.incident_id,
                expected_version=self._incident_version,
                **{field_names[field]: extraction.value},
            )
            self._incident_version = incident.version
            if field is IntakeField.EXACT_LOCATION:
                await self._start_location_resolution(
                    extraction.value, partial_transcripts
                )

        if self._intake.status is IntakeStatus.BLOCKED:
            await self._emit_failure("intake.blocked", "required_intake_missing")
            return
        if self._intake.status is IntakeStatus.COMPLETE:
            await self._continue_after_intake()
            return
        assert transition.prompt_template_id is not None
        if await self._preempt_intake(transition.prompt_template_id):
            return
        await self._emit_template(transition.prompt_template_id, after="intake")

    async def _start_location_resolution(
        self, raw_location: str, partial_transcripts: tuple[str, ...]
    ) -> None:
        self._location_attempts += 1
        self._location_confirmed = False
        attempt = self._location_attempts
        self._pending_location_result = None
        if self._location_agent is None:
            incident = await self._repository.patch_location(
                self.incident_id,
                expected_version=self._incident_version,
                location_status="provider_unavailable",
                location_source=None,
            )
            self._incident_version = incident.version
            await self._repository.append_event(
                self.incident_id,
                event_type="location.provider_unavailable",
                data={"attempt": attempt, "provider": "mapbox"},
            )
            return

        incident = await self._repository.patch_location(
            self.incident_id,
            expected_version=self._incident_version,
            location_status="normalizing",
            location_source="caller_voice",
        )
        self._incident_version = incident.version
        self._location_task = asyncio.create_task(
            self._run_location_resolution(
                raw_location, partial_transcripts, attempt
            ),
            name=f"location:{self.incident_id}:{attempt}",
        )

    async def _run_location_resolution(
        self,
        raw_location: str,
        partial_transcripts: tuple[str, ...],
        attempt: int,
    ) -> None:
        started = time.monotonic()
        result: LocationResult | None = None
        error_type: str | None = None
        try:
            assert self._location_agent is not None
            result = await self._location_agent.resolve(
                raw_location, partial_transcripts
            )
        except asyncio.CancelledError:
            return
        except LocationResolutionError as exc:
            error_type = type(exc).__name__
        except Exception as exc:
            error_type = type(exc).__name__
        if not self._worker_closing:
            await self._events.put(
                _Event(
                    "location_result",
                    {
                        "attempt": attempt,
                        "result": result,
                        "error_type": error_type,
                        "duration_ms": round((time.monotonic() - started) * 1000),
                    },
                )
            )

    async def _handle_location_result(
        self,
        *,
        attempt: int,
        result: LocationResult | None,
        error_type: str | None,
        duration_ms: int,
    ) -> None:
        if self._state is not RuntimeState.ACTIVE or attempt != self._location_attempts:
            return
        self._location_task = None
        log_event(
            "location_resolution_completed",
            incident_id=str(self.incident_id),
            attempt=attempt,
            duration_ms=duration_ms,
            outcome=(result.status.value if result is not None else "provider_unavailable"),
            error_type=error_type,
        )
        if result is None:
            incident = await self._repository.patch_location(
                self.incident_id,
                expected_version=self._incident_version,
                location_status="provider_unavailable",
            )
            self._incident_version = incident.version
            await self._repository.append_event(
                self.incident_id,
                event_type="location.provider_unavailable",
                data={
                    "attempt": attempt,
                    "error_type": error_type,
                    "duration_ms": duration_ms,
                },
            )
            return

        status = result.status.value
        incident = await self._repository.patch_location(
            self.incident_id,
            expected_version=self._incident_version,
            normalized_location=result.normalized_text,
            location_status=status,
            location_source="caller_voice",
        )
        self._incident_version = incident.version
        if result.correction_status is CorrectionStatus.SKIPPED:
            await self._repository.append_event(
                self.incident_id,
                event_type="location.normalization_skipped",
                data={"attempt": attempt},
            )

        if result.status is LocationMatchStatus.CONFIRMED:
            assert result.candidate is not None
            await self._confirm_location(
                result.candidate,
                result.normalized_text,
                source="mapbox_auto",
                duration_ms=duration_ms,
            )
            return

        if attempt >= 2:
            incident = await self._repository.patch_location(
                self.incident_id,
                expected_version=self._incident_version,
                location_status="unresolved",
            )
            self._incident_version = incident.version
            await self._repository.append_event(
                self.incident_id,
                event_type="location.unresolved",
                data={"attempt": attempt, "duration_ms": duration_ms},
            )
            return

        self._pending_location_result = result
        await self._repository.append_event(
            self.incident_id,
            event_type="location.candidate_pending",
            data={
                "attempt": attempt,
                "status": result.status.value,
                "duration_ms": duration_ms,
            },
        )
        await self._maybe_emit_location_dialog()

    async def _confirm_location(
        self,
        candidate: LocationCandidate,
        normalized_text: str,
        *,
        source: str,
        duration_ms: int | None = None,
    ) -> None:
        incident = await self._repository.patch_location(
            self.incident_id,
            expected_version=self._incident_version,
            latitude=candidate.latitude,
            longitude=candidate.longitude,
            geocoded_address=candidate.full_address,
            normalized_location=normalized_text,
            location_status=(
                "manually_confirmed" if source == "dispatcher" else "confirmed"
            ),
            location_source=source,
        )
        self._incident_version = incident.version
        self._pending_location_result = None
        self._location_confirmed = True
        await self._repository.append_event(
            self.incident_id,
            event_type="location.confirmed",
            data={
                "latitude": candidate.latitude,
                "longitude": candidate.longitude,
                "full_address": candidate.full_address,
                "feature_type": candidate.feature_type,
                "source": source,
                "duration_ms": duration_ms,
            },
        )

    async def _maybe_emit_location_dialog(self) -> bool:
        result = self._pending_location_result
        if (
            result is None
            or self._intake.status is not IntakeStatus.COMPLETE
            or self._pending_speak is not None
            or self._accepting_input
            or self._location_dialog_active
        ):
            return False
        self._location_dialog_active = True
        if (
            result.status is LocationMatchStatus.NEEDS_CONFIRMATION
            and result.candidate is not None
        ):
            await self._emit_template(
                "location.confirm_candidate",
                after="location_confirmation",
                values={"address": result.candidate.full_address},
            )
        else:
            await self._emit_template("location.repeat", after="location_repeat")
        return True

    async def _apply_location_confirmation(self, text: str) -> None:
        result = self._pending_location_result
        if result is None or result.candidate is None:
            self._location_dialog_active = False
            await self._continue_after_intake()
            return
        if self._is_affirmative(text):
            await self._confirm_location(
                result.candidate,
                result.normalized_text,
                source="caller_confirmed",
            )
            self._location_dialog_active = False
            await self._continue_after_intake()
            return
        await self._emit_template("location.repeat", after="location_repeat")

    async def _apply_location_repeat(
        self, text: str, partial_transcripts: tuple[str, ...]
    ) -> None:
        self._location_dialog_active = False
        self._pending_location_result = None
        if self._location_confirmed:
            await self._continue_after_intake()
            return
        incident = await self._repository.patch_caller_reported(
            self.incident_id,
            expected_version=self._incident_version,
            caller_reported_location=text,
        )
        self._incident_version = incident.version
        await self._repository.append_event(
            self.incident_id,
            event_type="location.replacement_recorded",
            data={"attempt": self._location_attempts + 1},
        )
        await self._start_location_resolution(text, partial_transcripts)
        await self._continue_after_intake()

    async def _handle_drain(self, playback_id: str) -> bool:
        self._require_active()
        pending = self._pending_speak
        if pending is None or pending.playback_id != playback_id:
            return False

        await self._repository.complete_action(
            self.incident_id,
            idempotency_key=f"speak:{pending.playback_id}",
            result={"playback_drained": True},
        )
        await self._repository.append_final_turn(
            self.incident_id,
            idempotency_key=f"agent:{pending.playback_id}",
            role="agent",
            content=pending.text,
        )
        after = self._after_drain
        spoken_template = pending.template
        self._pending_speak = None
        self._after_drain = None

        if after == "greeting":
            await self._emit_listen("emergency")
        elif after == "intake":
            if self._retrieval_state in {
                RetrievalState.FAILED,
                RetrievalState.TIMED_OUT,
            }:
                await self._emit_failure("system.provider_failure", "retrieval_failed")
            elif await self._preempt_intake(spoken_template):
                pass
            else:
                await self._emit_listen("intake")
        elif after == "wait":
            if self._retrieval_state is not RetrievalState.PENDING:
                await self._continue_after_intake()
        elif after == "clarification":
            await self._emit_listen("clarification")
        elif after == "location_confirmation":
            await self._emit_listen("location_confirmation")
        elif after == "location_repeat":
            await self._emit_listen("location_repeat")
        elif after == "policy":
            await self._after_policy_speech(spoken_template)
        elif after == "failure":
            await self._finish_terminal(self._terminal_reason or "failed")
        elif after == "terminal":
            await self._finish_terminal(self._terminal_reason or "assignment_complete")
        else:
            raise AssertionError(f"unknown playback continuation: {after}")
        return True

    async def _emit_listen(self, expected: str) -> None:
        self._require_active()
        if self._pending_speak is not None:
            raise InvalidConversationState("cannot listen while playback is pending")
        self._listening_epoch += 1
        self._accepting_input = True
        self._expected_input = expected
        expected_input = expected
        if expected == "intake" and self._intake.current_field is not None:
            expected_input = self._intake.current_field.value
        await self._outbound.put(
            Listen(
                listening_epoch=self._listening_epoch,
                expected_input=expected_input,
                agent_context=self._last_agent_text,
            )
        )

    async def _emit_template(
        self,
        template_id: str,
        *,
        after: str,
        values: Mapping[str, str] | None = None,
        terminal: bool | None = None,
    ) -> Speak:
        self._require_active()
        if self._pending_speak is not None:
            raise InvalidConversationState("only one playback may be pending")
        template = get_template(template_id, self._language)
        speech = await self._wording.render(template, values=values or {})
        self._speak_counter += 1
        playback_id = f"{self.incident_id}:playback:{self._speak_counter}"
        command = Speak(
            playback_id=playback_id,
            template=template.template_id,
            version=template.version,
            language=template.language,
            text=speech.text,
            source="critical_template",
            terminal=template.terminal if terminal is None else terminal,
        )
        await self._repository.reserve_action(
            self.incident_id,
            idempotency_key=f"speak:{playback_id}",
            action_type="speak",
            details=command.model_dump(mode="json"),
        )
        self._accepting_input = False
        self._expected_input = None
        self._pending_speak = command
        self._last_agent_text = command.text
        self._after_drain = after
        await self._outbound.put(command)
        return command

    async def _start_retrieval(self, query: str, *, attempt: int) -> None:
        if self._retrieval_task is not None:
            raise InvalidConversationState("a retrieval is already running")
        _, incident = await self._repository.start_retrieval(
            self.incident_id,
            attempt=attempt,
            expected_version=self._incident_version,
        )
        self._incident_version = incident.version
        self._retrieval_attempts = attempt
        self._retrieval_state = RetrievalState.PENDING
        self._wait_emitted = False
        self._retrieval_task = asyncio.create_task(
            self._run_retrieval(query, attempt),
            name=f"retrieval:{self.incident_id}:{attempt}",
        )

    async def _run_retrieval(self, query: str, attempt: int) -> None:
        state = RetrievalState.WEAK
        result: RetrievalResult | None = None
        error_type: str | None = None
        try:
            result = await asyncio.wait_for(
                self._retrieval_service.retrieve(
                    query, request_id=f"{self.incident_id}:attempt-{attempt}"
                ),
                timeout=self._retrieval_timeout,
            )
            state = RetrievalState.STRONG if result.strong else RetrievalState.WEAK
        except asyncio.TimeoutError:
            state = RetrievalState.TIMED_OUT
        except asyncio.CancelledError:
            return
        except Exception as exc:
            state = RetrievalState.FAILED
            error_type = type(exc).__name__
        if not self._worker_closing:
            await self._events.put(
                _Event(
                    "retrieval_result",
                    {
                        "attempt": attempt,
                        "state": state,
                        "result": result,
                        "error_type": error_type,
                    },
                )
            )

    async def _handle_retrieval_result(
        self,
        *,
        attempt: int,
        state: RetrievalState,
        result: RetrievalResult | None,
        error_type: str | None,
    ) -> None:
        if self._state is not RuntimeState.ACTIVE or attempt != self._retrieval_attempts:
            return
        self._retrieval_task = None
        self._retrieval_state = state
        event_data: dict[str, Any] = {"attempt": attempt, "outcome": state.value}
        if result is not None:
            event_data.update(
                confidence=result.confidence,
                reason_code=result.reason_code,
            )
        if error_type is not None:
            event_data["error_type"] = error_type
        await self._repository.append_event(
            self.incident_id,
            event_type="retrieval.outcome",
            data=event_data,
        )

        if state is RetrievalState.STRONG:
            if result is None or result.sop_id is None:
                self._retrieval_state = RetrievalState.WEAK
            else:
                # get_policy also prevents an unmapped retrieval result from being locked.
                get_policy(result.sop_id)
                _, incident = await self._repository.complete_retrieval(
                    self.incident_id,
                    attempt=attempt,
                    expected_version=self._incident_version,
                    sop_id=result.sop_id,
                )
                self._incident_version = incident.version
                self._locked_sop_id = result.sop_id
                self._policy_cursor = PolicyCursor(sop_id=result.sop_id)
                await self._repository.append_event(
                    self.incident_id,
                    event_type="conversation.policy.locked",
                    data={"sop_id": result.sop_id, "attempt": attempt},
                )

        if self._retrieval_state in {
            RetrievalState.FAILED,
            RetrievalState.TIMED_OUT,
        }:
            if self._pending_speak is None:
                await self._emit_failure("system.provider_failure", "retrieval_failed")
            return
        if self._locked_sop_id in {self._FIRE_SOP, self._ROAD_SOP}:
            if self._pending_speak is None:
                if self._intake.status is IntakeStatus.COLLECTING:
                    self._intake_policy_preemption_used = True
                    self._resume_intake_template = self._current_intake_template()
                await self._emit_next_policy()
            return
        if self._intake.status is IntakeStatus.COMPLETE and self._pending_speak is None:
            await self._continue_after_intake()

    async def _continue_after_intake(self) -> None:
        if await self._maybe_emit_location_dialog():
            return
        if self._retrieval_state is RetrievalState.PENDING:
            if not self._wait_emitted:
                self._wait_emitted = True
                await self._emit_template("system.wait_for_rag", after="wait")
            return
        if self._retrieval_state is RetrievalState.WEAK:
            if self._retrieval_attempts == 1:
                await self._emit_template(
                    "system.retrieval_clarification", after="clarification"
                )
            else:
                await self._emit_failure("system.provider_failure", "retrieval_weak")
            return
        if self._retrieval_state in {
            RetrievalState.FAILED,
            RetrievalState.TIMED_OUT,
        }:
            await self._emit_failure("system.provider_failure", "retrieval_failed")
            return
        if self._retrieval_state is RetrievalState.STRONG:
            await self._emit_next_policy()

    async def _preempt_intake(self, resume_template: str) -> bool:
        if (
            self._locked_sop_id not in {self._FIRE_SOP, self._ROAD_SOP}
            or self._intake_policy_preemption_used
        ):
            return False
        self._intake_policy_preemption_used = True
        self._resume_intake_template = resume_template
        await self._emit_next_policy()
        return True

    async def _emit_next_policy(self, *, compressions_confirmed: bool = False) -> None:
        assert self._policy_cursor is not None
        turn = next_policy_template(
            self._policy_cursor,
            first_emergency_text=self._initial_statement or "",
            compressions_started_confirmed=compressions_confirmed,
        )
        self._policy_cursor = turn.cursor
        if turn.template_id is None:
            return
        if turn.terminal:
            await self._emit_terminal_assignment()
            return
        await self._emit_template(turn.template_id, after="policy")

    async def _after_policy_speech(self, template_id: str) -> None:
        if self._locked_sop_id in {self._FIRE_SOP, self._ROAD_SOP}:
            # Walk the full selected branch sequence, then wrap up. Intake may
            # be resumed mid-guidance if it was preempted by the first statement.
            if self._resume_intake_template is not None:
                template = self._resume_intake_template
                self._resume_intake_template = None
                await self._emit_template(template, after="intake")
            elif await self._maybe_emit_location_dialog():
                return
            else:
                await self._emit_next_policy()
            return

        if self._locked_sop_id == self._CARDIAC_SOP:
            if template_id in {
                "cardiac.check_response",
                "cardiac.check_breathing",
                "cardiac.compressions_started",
            }:
                self._policy_waiting_template = template_id
                await self._emit_listen("policy")
            elif await self._maybe_emit_location_dialog():
                return
            else:
                await self._emit_next_policy()
            return

        # Universal SOPs: walk the authored steps, then wrap up. A
        # critical-question step pauses for one answer which is logged as an
        # event (G1) but does not branch the spoken script.
        if template_id in self._CRITICAL_QUESTION_TEMPLATES:
            self._policy_waiting_template = template_id
            await self._emit_listen("policy")
        elif await self._maybe_emit_location_dialog():
            return
        else:
            await self._emit_next_policy()

    async def _apply_policy_response(self, text: str) -> None:
        waiting = self._policy_waiting_template
        self._policy_waiting_template = None
        if waiting == "cardiac.compressions_started":
            if self._is_yes(text):
                await self._emit_next_policy(compressions_confirmed=True)
            else:
                await self._emit_next_policy()
            return
        if waiting in {"cardiac.check_response", "cardiac.check_breathing"}:
            if self._is_affirmative(text):
                await self._emit_terminal_assignment()
                return
            await self._emit_next_policy()
            return
        if waiting in self._CRITICAL_QUESTION_TEMPLATES:
            await self._repository.append_event(
                self.incident_id,
                event_type="conversation.critical_question.answered",
                data={"question": waiting, "answer": text},
            )
            await self._emit_next_policy()
            return
        raise InvalidConversationState("no policy question is awaiting a response")

    @staticmethod
    def _is_yes(text: str) -> bool:
        words = set(re.findall(r"[a-z0-9]+", text.casefold()))
        return bool(
            words
            & {
                "yes",
                "yeah",
                "yep",
                "started",
                "done",
                "ya",
                "benar",
                "sudah",
            }
        )

    @staticmethod
    def _is_affirmative(text: str) -> bool:
        words = set(re.findall(r"[a-z0-9]+", text.casefold()))
        if words & {"no", "not", "isnt", "tidak", "tak", "bukan", "belum"}:
            return False
        return bool(
            words
            & {
                "yes",
                "yeah",
                "yep",
                "ya",
                "benar",
                "responsive",
                "sedar",
                "normally",
                "normal",
            }
        )

    async def _emit_terminal_assignment(self) -> None:
        policy = get_policy(self._locked_sop_id or "")
        agencies = self._format_agencies(tuple(agency.value for agency in policy.agencies))
        self._terminal_reason = "assignment_complete"
        await self._emit_template(
            "terminal.simulated_agency_assignment",
            after="terminal",
            values={"agencies": agencies},
            terminal=True,
        )

    def _format_agencies(self, agencies: tuple[str, ...]) -> str:
        labels_en = {
            "ambulance": "ambulance",
            "police": "police",
            "fire_and_rescue": "fire and rescue",
        }
        labels_ms = {
            "ambulance": "ambulans",
            "police": "polis",
            "fire_and_rescue": "bomba dan penyelamat",
        }
        labels = labels_ms if self._language == Language.MALAY else labels_en
        rendered = [labels[item] for item in agencies]
        conjunction = " dan " if self._language == Language.MALAY else " and "
        if len(rendered) == 1:
            return rendered[0]
        if len(rendered) == 2:
            return conjunction.join(rendered)
        return ", ".join(rendered[:-1]) + conjunction + rendered[-1]

    async def _emit_failure(self, template_id: str, reason: str) -> None:
        self._terminal_reason = reason
        await self._emit_template(template_id, after="failure", terminal=True)

    async def _finish_terminal(self, reason: str) -> None:
        incident = await self._repository.close_incident(
            self.incident_id,
            expected_version=self._incident_version,
            closure_reason=reason,
        )
        self._incident_version = incident.version
        self._state = RuntimeState.CLOSED
        self._accepting_input = False
        self._terminal_reason = reason
        await self._outbound.put(End(reason=reason))
        await self._notify_terminal()

    async def _terminate(self, *, killed: bool, reason: str) -> None:
        if self._state in {RuntimeState.CLOSED, RuntimeState.KILLED}:
            return
        if self._state is RuntimeState.NEW:
            self._state = RuntimeState.KILLED if killed else RuntimeState.CLOSED
            self._terminal_reason = reason
            await self._outbound.put(End(reason=reason))
            await self._notify_terminal()
            return
        if self._retrieval_task is not None:
            self._retrieval_task.cancel()
            await asyncio.gather(self._retrieval_task, return_exceptions=True)
            self._retrieval_task = None
        if self._pending_speak is not None:
            await self._repository.cancel_action(
                self.incident_id,
                idempotency_key=f"speak:{self._pending_speak.playback_id}",
            )
            self._pending_speak = None
            self._after_drain = None
        operation = (
            self._repository.kill_incident if killed else self._repository.close_incident
        )
        for _ in range(8):
            try:
                incident = await operation(
                    self.incident_id,
                    expected_version=self._incident_version,
                    closure_reason=reason,
                )
                break
            except ConflictError:
                incident = await self._repository.get_incident(self.incident_id)
                if incident.status is not IncidentStatus.ACTIVE:
                    killed = incident.status is IncidentStatus.KILLED
                    reason = incident.closure_reason or reason
                    break
                self._incident_version = incident.version
        else:
            raise ConflictError("terminal incident transition did not converge")
        self._incident_version = incident.version
        self._state = RuntimeState.KILLED if killed else RuntimeState.CLOSED
        self._accepting_input = False
        self._expected_input = None
        self._terminal_reason = reason
        await self._outbound.put(End(reason=reason))
        await self._notify_terminal()

    async def _notify_terminal(self) -> None:
        if self._terminal_notified or self._on_terminal is None:
            return
        self._terminal_notified = True
        result = self._on_terminal(self.incident_id)
        if result is not None:
            await result

    def _current_intake_template(self) -> str:
        field = self._intake.current_field
        if field is None:
            raise InvalidConversationState("intake has no current prompt")
        retry = self._intake.attempt_count(field) == 1
        return f"intake.{field.value}{'.retry' if retry else ''}"

    def _require_active(self) -> None:
        if self._state is not RuntimeState.ACTIVE:
            raise InvalidConversationState("conversation is not active")

    def _snapshot(self) -> ConversationSnapshot:
        return ConversationSnapshot(
            incident_id=self.incident_id,
            state=self._state,
            language=self._language,
            initial_emergency_statement=self._initial_statement,
            intake=self._intake,
            retrieval_state=self._retrieval_state,
            retrieval_attempts=self._retrieval_attempts,
            locked_sop_id=self._locked_sop_id,
            pending_playback_id=(
                self._pending_speak.playback_id if self._pending_speak else None
            ),
            listening_epoch=self._listening_epoch,
            accepting_input=self._accepting_input,
            terminal_reason=self._terminal_reason,
        )
