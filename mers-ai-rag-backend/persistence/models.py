from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Mapping
from uuid import UUID


class IncidentStatus(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    KILLED = "killed"


class RetrievalStatus(StrEnum):
    STARTED = "started"
    COMPLETED = "completed"


class ActionStatus(StrEnum):
    RESERVED = "reserved"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class UnsetType:
    __slots__ = ()


UNSET = UnsetType()


@dataclass(frozen=True, slots=True)
class Incident:
    id: UUID
    status: IncidentStatus
    version: int
    language: str
    consent_version: str
    consent_accepted_at: datetime
    closure_reason: str | None
    caller_reported_name: str | None
    caller_reported_location: str | None
    caller_reported_callback: str | None
    sop_id: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    geocoded_address: str | None = None
    normalized_location: str | None = None
    location_status: str = "unavailable"
    location_source: str | None = None


@dataclass(frozen=True, slots=True)
class ConversationTurn:
    id: UUID
    incident_id: UUID
    idempotency_key: str
    role: str
    content: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RetrievalAttempt:
    id: UUID
    incident_id: UUID
    attempt: int
    status: RetrievalStatus
    selected_sop_id: str | None
    started_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class Action:
    id: UUID
    incident_id: UUID
    idempotency_key: str
    action_type: str
    details: Mapping[str, Any]
    status: ActionStatus
    result: Mapping[str, Any] | None
    created_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None


@dataclass(frozen=True, slots=True)
class IncidentEvent:
    id: int
    incident_id: UUID
    event_type: str
    data: Mapping[str, Any]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CredentialGrant:
    id: UUID
    incident_id: UUID
    scope: str
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CredentialIssue:
    token: str
    grant: CredentialGrant


@dataclass(frozen=True, slots=True)
class IncidentArchiveInput:
    incident_id: UUID
    caller_reported_name: str | None
    caller_reported_location: str | None
    caller_reported_callback: str | None
    sop_id: str | None
    language: str
    status: IncidentStatus
    closure_reason: str
    incident_created_at: datetime
    incident_updated_at: datetime
    expires_at: datetime
    dispatcher_subject: str
    latitude: float | None = None
    longitude: float | None = None
    geocoded_address: str | None = None
    normalized_location: str | None = None
    location_status: str = "unavailable"
    location_source: str | None = None


@dataclass(frozen=True, slots=True)
class IncidentArchive:
    incident_id: UUID
    status: IncidentStatus
    archived_at: datetime
    expires_at: datetime
    dispatcher_subject: str


@dataclass(frozen=True, slots=True)
class ArchiveWriteResult:
    archive: IncidentArchive
    created: bool
