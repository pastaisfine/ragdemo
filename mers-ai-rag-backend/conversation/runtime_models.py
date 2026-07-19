from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from conversation.models import IntakeState, Language


class RetrievalState(StrEnum):
    IDLE = "idle"
    PENDING = "pending"
    STRONG = "strong"
    WEAK = "weak"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


class RuntimeState(StrEnum):
    NEW = "new"
    ACTIVE = "active"
    CLOSED = "closed"
    KILLED = "killed"


class Speak(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["speak"] = "speak"
    playback_id: str
    template: str
    version: str
    language: Language
    text: str
    source: str
    terminal: bool = False


class Listen(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["listen"] = "listen"
    listening_epoch: int = Field(ge=1)
    expected_input: str = "unknown"
    agent_context: str = ""


class End(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["end"] = "end"
    reason: str


OutboundCommand = Annotated[Speak | Listen | End, Field(discriminator="type")]


class ConversationSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    incident_id: UUID
    state: RuntimeState
    language: Language
    initial_emergency_statement: str | None
    intake: IntakeState
    retrieval_state: RetrievalState
    retrieval_attempts: int
    locked_sop_id: str | None
    pending_playback_id: str | None
    listening_epoch: int
    accepting_input: bool
    terminal_reason: str | None
