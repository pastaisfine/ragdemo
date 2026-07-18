from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Language(str, Enum):
    EN = "en"
    MS = "ms"
    ENGLISH = "en"
    MALAY = "ms"


class IntakeField(str, Enum):
    CALLER_NAME = "caller_name"
    EXACT_LOCATION = "exact_location"
    CALLBACK_NUMBER = "callback_number"


INTAKE_ORDER = (
    IntakeField.CALLER_NAME,
    IntakeField.EXACT_LOCATION,
    IntakeField.CALLBACK_NUMBER,
)


class IntakeStatus(str, Enum):
    COLLECTING = "collecting"
    COMPLETE = "complete"
    BLOCKED = "blocked"


class RawCallerValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    raw: str
    verified: Literal[False] = False


class IntakeAttempt(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: IntakeField
    count: int = Field(ge=1, le=2)


class IntakeState(BaseModel):
    model_config = ConfigDict(frozen=True)

    language: Language = Language.ENGLISH
    current_field: IntakeField | None = IntakeField.CALLER_NAME
    status: IntakeStatus = IntakeStatus.COLLECTING
    caller_name: RawCallerValue | None = None
    exact_location: RawCallerValue | None = None
    callback_number: RawCallerValue | None = None
    attempts: tuple[IntakeAttempt, ...] = ()

    def attempt_count(self, field: IntakeField) -> int:
        return next((item.count for item in self.attempts if item.field == field), 0)


class IntakeTransition(BaseModel):
    model_config = ConfigDict(frozen=True)

    state: IntakeState
    accepted: bool
    retry: bool = False
    skipped: bool = False
    prompt_template_id: str | None = None


class SpeechAct(str, Enum):
    ACTION = "action"
    QUESTION = "question"


class GeneratedSpeech(BaseModel):
    """A generated turn constrained to one declared action or one question."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    language: Language
    act: SpeechAct
    text: str = Field(min_length=1)
