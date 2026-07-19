from datetime import datetime
from enum import Enum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SessionStatus(str, Enum):
    CONNECTED = "connected"
    ENDED = "ended"
    EXPIRED = "expired"


class RetrievalStatus(str, Enum):
    IDLE = "idle"
    RETRIEVING = "retrieving"
    LOCKED = "locked"
    WEAK = "weak"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


class TranscriptPurpose(str, Enum):
    EMERGENCY = "emergency"
    EMERGENCY_CLARIFICATION = "emergency_clarification"
    CALLER_DETAIL = "caller_detail"
    OTHER = "other"


class TranscriptEntry(BaseModel):
    turn_id: str
    role: str
    text: str
    final: bool
    timestamp: datetime


class LockedSOP(BaseModel):
    sop_id: str
    skill_name: str | None = None
    emergency_type: str | None = None
    priority_level: str | None = None
    full_sop_ref: str | None = None


class SessionSnapshot(BaseModel):
    session_id: str
    status: SessionStatus
    created_at: datetime
    last_activity_at: datetime
    ended_at: datetime | None = None
    transcript_entries: list[TranscriptEntry] = Field(default_factory=list)
    partial_transcript: TranscriptEntry | None = None
    retrieval_attempts: int = 0
    retrieval_status: RetrievalStatus = RetrievalStatus.IDLE
    retrieval_confidence: str | None = None
    retrieval_reason: str | None = None
    locked_sop: LockedSOP | None = None
    error: str | None = None


class CreateSessionResponse(BaseModel):
    session_id: str
    status: SessionStatus
    greeting: str


class TranscriptRequest(BaseModel):
    text: str = Field(..., min_length=1)
    final: bool
    purpose: TranscriptPurpose = TranscriptPurpose.OTHER
    turn_id: str | None = None


class TranscriptAcceptedResponse(BaseModel):
    accepted: bool = True
    duplicate: bool = False
    turn_id: str
    retrieval_started: bool = False
    retrieval_status: RetrievalStatus


class DashboardEvent(BaseModel):
    id: int
    type: str
    session_id: str | None
    timestamp: datetime
    snapshot: SessionSnapshot | None


class VoiceReadinessResponse(BaseModel):
    ready: bool
    missing: list[str] = Field(default_factory=list)
    persistence_ready: bool = True
    issues: list[str] = Field(default_factory=list)
    assemblyai_model: str
    cartesia_model: str


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted: Literal[True]
    version: str = Field(min_length=1, max_length=64, pattern=r".*\S.*")


class PublicCreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["en", "ms"]
    consent: ConsentRequest


class PublicCreateSessionResponse(BaseModel):
    incident_id: UUID
    session_id: UUID
    call_token: str
    expires_at: datetime
    status: str


class CallerSessionStatus(BaseModel):
    session_id: UUID
    status: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


class AudioTicketResponse(BaseModel):
    ticket: str
    expires_at: datetime


class IncidentSummary(BaseModel):
    id: UUID
    status: str
    sop_id: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


class DispatcherTurn(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime


class DispatcherAction(BaseModel):
    id: UUID
    idempotency_key: str
    action_type: str
    details: dict[str, Any]
    status: str
    result: dict[str, Any] | None
    created_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None


class DispatcherRetrievalAttempt(BaseModel):
    id: UUID
    attempt: int
    status: str
    selected_sop_id: str | None
    started_at: datetime
    completed_at: datetime | None


class DispatcherIncident(IncidentSummary):
    version: int
    language: Literal["en", "ms"]
    consent_version: str
    consent_accepted_at: datetime
    closure_reason: str | None
    caller_reported_name: str | None
    caller_reported_location: str | None
    caller_reported_callback: str | None
    latitude: float | None = None
    longitude: float | None = None
    geocoded_address: str | None = None
    normalized_location: str | None = None
    location_status: str = "unavailable"
    location_source: str | None = None


class DispatcherLocationCandidate(BaseModel):
    mapbox_id: str
    name: str
    full_address: str
    feature_type: str
    latitude: float
    longitude: float
    score: float


class DispatcherLocationSearchResponse(BaseModel):
    query: str
    candidates: list[DispatcherLocationCandidate]


class DispatcherLocationSelectRequest(BaseModel):
    query: str = Field(min_length=2, max_length=256)
    mapbox_id: str = Field(min_length=1, max_length=512)
    idempotency_key: str = Field(min_length=1, max_length=128)


class DispatcherLocationSelectResponse(BaseModel):
    incident_id: UUID
    confirmed: Literal[True] = True
    candidate: DispatcherLocationCandidate


class DispatcherIncidentDetail(BaseModel):
    incident: DispatcherIncident
    final_turns: list[DispatcherTurn]
    actions: list[DispatcherAction]
    retrieval_attempts: list[DispatcherRetrievalAttempt]


class StopAgentResponse(BaseModel):
    incident_id: UUID
    status: str
    stopped: bool


class ArchiveIncidentResponse(BaseModel):
    incident_id: UUID
    status: Literal["closed", "killed"]
    archived: Literal[True] = True
    created: bool
    archived_at: datetime
    expires_at: datetime
    dispatcher_subject: str
