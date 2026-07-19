from dataclasses import FrozenInstanceError

import pytest
from pydantic import ValidationError

from conversation import ARCHITECTURE_LABEL, PLANNED_IMPLEMENTATION
from conversation.cache import build_cache_key
from conversation.intake import advance_intake
from conversation.models import (
    GeneratedSpeech,
    IntakeField,
    IntakeState,
    IntakeStatus,
    Language,
    SpeechAct,
)
from conversation.speech import SpeechGuardError, validate_speech
from conversation.templates import CRITICAL_TEMPLATES, ReviewStatus, get_template


def test_architecture_contract_names_future_orchestrator_without_implementing_it():
    assert ARCHITECTURE_LABEL == "Main Voice Agent"
    assert PLANNED_IMPLEMENTATION == "ConversationOrchestrator"


def test_intake_order_preserves_raw_unverified_values():
    state = IntakeState(language=Language.ENGLISH)

    named = advance_intake(state, "  Aisyah  ").state
    located = advance_intake(named, "Lot 7, Jalan Ampang").state
    complete = advance_intake(located, "+60 12-345 6789").state

    assert named.current_field == IntakeField.EXACT_LOCATION
    assert located.current_field == IntakeField.CALLBACK_NUMBER
    assert complete.status == IntakeStatus.COMPLETE
    assert complete.current_field is None
    assert complete.caller_name.raw == "  Aisyah  "
    assert complete.exact_location.verified is False
    assert complete.callback_number.verified is False


def test_missing_name_gets_one_retry_then_intake_continues():
    first = advance_intake(IntakeState(), "")
    second = advance_intake(first.state, None)

    assert first.retry is True
    assert first.prompt_template_id == "intake.caller_name.retry"
    assert second.skipped is True
    assert second.state.current_field == IntakeField.EXACT_LOCATION
    assert second.state.caller_name is None
    assert second.state.attempt_count(IntakeField.CALLER_NAME) == 2


@pytest.mark.parametrize("blocked_field", [IntakeField.EXACT_LOCATION, IntakeField.CALLBACK_NUMBER])
def test_missing_required_intake_fields_block_after_one_retry(blocked_field):
    state = IntakeState(current_field=blocked_field)
    first = advance_intake(state, "  ")
    second = advance_intake(first.state, "")

    assert first.retry is True
    assert second.state.status == IntakeStatus.BLOCKED
    assert second.state.current_field == blocked_field


def test_every_critical_template_has_english_and_malay_metadata():
    template_ids = {template_id for template_id, _ in CRITICAL_TEMPLATES}
    for template_id in template_ids:
        english = get_template(template_id, Language.ENGLISH)
        malay = get_template(template_id, Language.MALAY)
        assert english.metadata.prototype_review_required is False
        assert english.metadata.review_status == ReviewStatus.PROTOTYPE_APPROVED
        assert malay.metadata.prototype_review_required is True
        assert malay.metadata.review_status == ReviewStatus.PROTOTYPE_REVIEW_REQUIRED


def test_critical_templates_are_versioned_and_frozen():
    template = get_template("cardiac.start_compressions", Language.ENGLISH)
    assert template.version == "1.0.0"
    with pytest.raises((ValidationError, FrozenInstanceError)):
        template.text = "Changed"


@pytest.mark.parametrize(
    "text",
    [
        "The ambulance is on the way.",
        "We have dispatched responders.",
        "Ambulans sedang dalam perjalanan.",
        "Kami telah menghantar polis.",
    ],
)
def test_speech_guard_rejects_real_dispatch_claims(text):
    with pytest.raises(SpeechGuardError, match="Real dispatch claims"):
        validate_speech(
            GeneratedSpeech(language=Language.ENGLISH, act=SpeechAct.ACTION, text=text)
        )


def test_terminal_simulated_assignment_is_allowed():
    template = get_template("terminal.simulated_agency_assignment", Language.ENGLISH)
    speech = template.render(agencies="ambulance and police")

    assert template.terminal is True
    assert speech.text == (
        "Please stay calm. In this simulation, ambulance and police would now be "
        "assigned to your reported location."
    )


def test_new_integration_templates_are_bilingual_and_pass_the_guard():
    template_ids = (
        "system.training_greeting",
        "system.wait_for_rag",
        "system.retrieval_clarification",
        "intake.blocked",
        "intake.failure",
        "system.provider_failure",
        "cardiac.use_speakerphone",
    )

    for template_id in template_ids:
        for language in Language:
            rendered = get_template(template_id, language).render()
            assert validate_speech(rendered) == rendered

    malay_terminal = get_template(
        "terminal.simulated_agency_assignment", Language.MS
    ).render(agencies="ambulans dan polis")
    assert validate_speech(malay_terminal) == malay_terminal


def test_every_critical_template_renders_through_the_guard():
    for template in CRITICAL_TEMPLATES.values():
        rendered = template.render(
            agencies="simulated responders",
            address="Atria Shopping Gallery, Damansara Jaya",
        )
        assert validate_speech(rendered) == rendered


def test_speech_guard_enforces_one_action_or_question():
    with pytest.raises(SpeechGuardError, match="only one"):
        validate_speech(
            GeneratedSpeech(
                language=Language.ENGLISH,
                act=SpeechAct.ACTION,
                text="Move away from traffic. Stay behind the barrier.",
            )
        )
    with pytest.raises(SpeechGuardError, match="exactly one"):
        validate_speech(
            GeneratedSpeech(
                language=Language.ENGLISH,
                act=SpeechAct.QUESTION,
                text="Are they awake",
            )
        )


def test_cache_key_changes_for_every_static_input():
    base = ("cardiac.start_compressions", "1.0.0", "en", "voice-a", "model-a", "wav")
    original = build_cache_key(*base)

    for index in range(len(base)):
        changed = list(base)
        changed[index] = f"{changed[index]}-changed"
        assert build_cache_key(*changed) != original

    assert build_cache_key(
        template=base[0],
        version=base[1],
        language=base[2],
        voice=base[3],
        model=base[4],
        format=base[5],
    ) == original
