from conversation.models import (
    INTAKE_ORDER,
    IntakeAttempt,
    IntakeField,
    IntakeState,
    IntakeStatus,
    IntakeTransition,
    RawCallerValue,
)


def _attempts_with_count(
    state: IntakeState, field: IntakeField, count: int
) -> tuple[IntakeAttempt, ...]:
    remaining = tuple(item for item in state.attempts if item.field != field)
    return (*remaining, IntakeAttempt(field=field, count=count))


def _next_field(field: IntakeField) -> IntakeField | None:
    index = INTAKE_ORDER.index(field) + 1
    return INTAKE_ORDER[index] if index < len(INTAKE_ORDER) else None


def _prompt_id(field: IntakeField, *, retry: bool = False) -> str:
    suffix = ".retry" if retry else ""
    return f"intake.{field.value}{suffix}"


def advance_intake(state: IntakeState, raw_value: str | None) -> IntakeTransition:
    """Apply one caller response without normalizing or verifying caller data."""
    if state.status != IntakeStatus.COLLECTING or state.current_field is None:
        raise ValueError("Intake is not accepting another response.")

    field = state.current_field
    attempt_count = state.attempt_count(field) + 1
    if attempt_count > 2:
        raise ValueError(f"Retry limit already reached for {field.value}.")

    attempts = _attempts_with_count(state, field, attempt_count)
    if raw_value is not None and raw_value.strip():
        following = _next_field(field)
        updates = {
            field.value: RawCallerValue(raw=raw_value),
            "attempts": attempts,
            "current_field": following,
            "status": (
                IntakeStatus.COMPLETE if following is None else IntakeStatus.COLLECTING
            ),
        }
        next_state = state.model_copy(update=updates)
        return IntakeTransition(
            state=next_state,
            accepted=True,
            prompt_template_id=_prompt_id(following) if following else None,
        )

    if attempt_count == 1:
        next_state = state.model_copy(update={"attempts": attempts})
        return IntakeTransition(
            state=next_state,
            accepted=False,
            retry=True,
            prompt_template_id=_prompt_id(field, retry=True),
        )

    if field == IntakeField.CALLER_NAME:
        following = IntakeField.EXACT_LOCATION
        next_state = state.model_copy(
            update={
                "attempts": attempts,
                "current_field": following,
            }
        )
        return IntakeTransition(
            state=next_state,
            accepted=False,
            skipped=True,
            prompt_template_id=_prompt_id(following),
        )

    blocked_state = state.model_copy(
        update={"attempts": attempts, "status": IntakeStatus.BLOCKED}
    )
    return IntakeTransition(state=blocked_state, accepted=False)
