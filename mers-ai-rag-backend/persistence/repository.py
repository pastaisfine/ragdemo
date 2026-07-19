from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable
from uuid import UUID

from persistence.models import (
    Action,
    ArchiveWriteResult,
    ConversationTurn,
    CredentialGrant,
    CredentialIssue,
    Incident,
    IncidentArchiveInput,
    IncidentEvent,
    IncidentStatus,
    RetrievalAttempt,
    UNSET,
    UnsetType,
)


class PersistenceError(RuntimeError):
    pass


class PersistenceUnavailableError(PersistenceError):
    pass


class ArchivePersistenceUnavailableError(PersistenceError):
    pass


class NotFoundError(PersistenceError):
    pass


class ConflictError(PersistenceError):
    pass


class ArchiveConflictError(ConflictError):
    pass


class VersionConflictError(ConflictError):
    pass


class TerminalIncidentError(ConflictError):
    pass


class ImmutableSopLockError(ConflictError):
    pass


@runtime_checkable
class IncidentRepository(Protocol):
    async def create_incident(
        self,
        *,
        language: str,
        consent_version: str,
        consent_accepted_at: datetime,
        caller_reported_name: str | None = None,
        caller_reported_location: str | None = None,
        caller_reported_callback: str | None = None,
        incident_id: UUID | None = None,
    ) -> Incident: ...

    async def get_incident(self, incident_id: UUID) -> Incident: ...

    async def patch_caller_reported(
        self,
        incident_id: UUID,
        *,
        expected_version: int,
        caller_reported_name: str | None | UnsetType = UNSET,
        caller_reported_location: str | None | UnsetType = UNSET,
        caller_reported_callback: str | None | UnsetType = UNSET,
    ) -> Incident: ...

    async def append_final_turn(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        role: str,
        content: str,
    ) -> ConversationTurn: ...

    async def list_final_turns(
        self, incident_id: UUID
    ) -> Sequence[ConversationTurn]: ...

    async def reserve_action(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        action_type: str,
        details: Mapping[str, Any] | None = None,
    ) -> Action: ...

    async def cancel_action(
        self, incident_id: UUID, *, idempotency_key: str
    ) -> Action: ...

    async def list_actions(self, incident_id: UUID) -> Sequence[Action]: ...

    async def complete_action(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        result: Mapping[str, Any] | None = None,
        allow_terminal: bool = False,
    ) -> Action: ...

    async def fail_action(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        result: Mapping[str, Any] | None = None,
        allow_terminal: bool = False,
    ) -> Action: ...

    async def start_retrieval(
        self, incident_id: UUID, *, attempt: int, expected_version: int
    ) -> tuple[RetrievalAttempt, Incident]: ...

    async def list_retrieval_attempts(
        self, incident_id: UUID
    ) -> Sequence[RetrievalAttempt]: ...

    async def complete_retrieval(
        self,
        incident_id: UUID,
        *,
        attempt: int,
        expected_version: int,
        sop_id: str,
    ) -> tuple[RetrievalAttempt, Incident]: ...

    async def append_event(
        self,
        incident_id: UUID,
        *,
        event_type: str,
        data: Mapping[str, Any] | None = None,
    ) -> IncidentEvent: ...

    async def patch_location(
        self,
        incident_id: UUID,
        *,
        expected_version: int,
        latitude: float | None | UnsetType = UNSET,
        longitude: float | None | UnsetType = UNSET,
        geocoded_address: str | None | UnsetType = UNSET,
        normalized_location: str | None | UnsetType = UNSET,
        location_status: str | UnsetType = UNSET,
        location_source: str | None | UnsetType = UNSET,
    ) -> Incident: ...

    async def list_events(
        self, incident_id: UUID, *, after_id: int = 0, limit: int = 100
    ) -> Sequence[IncidentEvent]: ...

    async def list_global_events(
        self, *, after_id: int = 0, limit: int = 100
    ) -> Sequence[IncidentEvent]: ...

    async def close_incident(
        self, incident_id: UUID, *, expected_version: int, closure_reason: str
    ) -> Incident: ...

    async def kill_incident(
        self, incident_id: UUID, *, expected_version: int, closure_reason: str
    ) -> Incident: ...

    async def list_active(self, *, limit: int = 5) -> Sequence[Incident]: ...

    async def list_recent(self, *, limit: int = 5) -> Sequence[Incident]: ...

    async def purge_expired(self) -> int: ...

    async def create_credential(
        self, incident_id: UUID, *, scope: str, ttl: timedelta
    ) -> CredentialIssue: ...

    async def validate_credential(
        self, token: str, *, incident_id: UUID, scope: str
    ) -> CredentialGrant | None: ...

    async def revoke_credential(
        self, credential_id: UUID, *, incident_id: UUID
    ) -> bool: ...

    async def consume_credential(
        self, token: str, *, incident_id: UUID, scope: str
    ) -> CredentialGrant | None: ...


@runtime_checkable
class IncidentArchiveRepository(Protocol):
    async def archive(self, record: IncidentArchiveInput) -> ArchiveWriteResult: ...

    async def purge_expired(self) -> int: ...


def require_text(value: str, field: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{field} must not be empty")
    return value


def require_language(value: str) -> str:
    if value not in {"en", "ms"}:
        raise ValueError("language must be en or ms")
    return value


def require_aware_datetime(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value


def require_limit(limit: int, *, maximum: int) -> int:
    if not 1 <= limit <= maximum:
        raise ValueError(f"limit must be between 1 and {maximum}")
    return limit


def require_status_active(incident: Incident) -> None:
    if incident.status is not IncidentStatus.ACTIVE:
        raise TerminalIncidentError(f"incident {incident.id} is {incident.status}")
