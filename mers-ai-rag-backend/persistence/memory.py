from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
from bisect import bisect_right
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, Callable, Mapping, Sequence
from uuid import UUID, uuid4

from persistence.models import (
    Action,
    ActionStatus,
    ConversationTurn,
    CredentialGrant,
    CredentialIssue,
    Incident,
    IncidentEvent,
    IncidentStatus,
    RetrievalAttempt,
    RetrievalStatus,
    UNSET,
    UnsetType,
)
from persistence.repository import (
    ConflictError,
    ImmutableSopLockError,
    NotFoundError,
    TerminalIncidentError,
    VersionConflictError,
    require_aware_datetime,
    require_language,
    require_limit,
    require_status_active,
    require_text,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class InMemoryIncidentRepository:
    """Deterministic repository with the same concurrency rules as Postgres."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = _utc_now,
        dashboard_max_limit: int = 100,
    ) -> None:
        if dashboard_max_limit < 1:
            raise ValueError("dashboard_max_limit must be positive")
        self._clock = clock
        self._dashboard_max_limit = dashboard_max_limit
        self._lock = asyncio.Lock()
        self._incidents: dict[UUID, Incident] = {}
        self._turns: dict[tuple[UUID, str], ConversationTurn] = {}
        self._retrievals: dict[tuple[UUID, int], RetrievalAttempt] = {}
        self._actions: dict[tuple[UUID, str], Action] = {}
        self._events: list[IncidentEvent] = []
        self._event_ids: list[int] = []
        self._credentials: dict[UUID, tuple[CredentialGrant, bytes]] = {}
        self._next_event_id = 1

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None:
            raise ValueError("clock must return a timezone-aware datetime")
        return value.astimezone(UTC)

    def _incident(self, incident_id: UUID) -> Incident:
        try:
            return self._incidents[incident_id]
        except KeyError as exc:
            raise NotFoundError(f"incident {incident_id} was not found") from exc

    def _record_event(
        self,
        incident_id: UUID,
        event_type: str,
        data: Mapping[str, Any] | None = None,
        *,
        now: datetime | None = None,
    ) -> IncidentEvent:
        event = IncidentEvent(
            self._next_event_id,
            incident_id,
            event_type,
            dict(data or {}),
            now or self._now(),
        )
        self._next_event_id += 1
        self._events.append(event)
        self._event_ids.append(event.id)
        return event

    @staticmethod
    def _check_version(incident: Incident, expected_version: int) -> None:
        if incident.version != expected_version:
            raise VersionConflictError(
                f"expected incident version {expected_version}, found {incident.version}"
            )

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
    ) -> Incident:
        language = require_language(language)
        consent_version = require_text(consent_version, "consent_version")
        consent_accepted_at = require_aware_datetime(
            consent_accepted_at, "consent_accepted_at"
        ).astimezone(UTC)
        now = self._now()
        incident = Incident(
            id=incident_id or uuid4(),
            status=IncidentStatus.ACTIVE,
            version=0,
            language=language,
            consent_version=consent_version,
            consent_accepted_at=consent_accepted_at,
            closure_reason=None,
            caller_reported_name=caller_reported_name,
            caller_reported_location=caller_reported_location,
            caller_reported_callback=caller_reported_callback,
            sop_id=None,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(hours=24),
        )
        async with self._lock:
            if incident.id in self._incidents:
                raise ConflictError(f"incident {incident.id} already exists")
            self._incidents[incident.id] = incident
            self._record_event(incident.id, "incident.created", now=now)
        return incident

    async def get_incident(self, incident_id: UUID) -> Incident:
        async with self._lock:
            return self._incident(incident_id)

    async def patch_caller_reported(
        self,
        incident_id: UUID,
        *,
        expected_version: int,
        caller_reported_name: str | None | UnsetType = UNSET,
        caller_reported_location: str | None | UnsetType = UNSET,
        caller_reported_callback: str | None | UnsetType = UNSET,
    ) -> Incident:
        changes = {
            "caller_reported_name": caller_reported_name,
            "caller_reported_location": caller_reported_location,
            "caller_reported_callback": caller_reported_callback,
        }
        supplied = {key: value for key, value in changes.items() if value is not UNSET}
        async with self._lock:
            incident = self._incident(incident_id)
            require_status_active(incident)
            self._check_version(incident, expected_version)
            if not supplied:
                return incident
            now = self._now()
            updated = replace(
                incident,
                **supplied,
                version=incident.version + 1,
                updated_at=now,
            )
            self._incidents[incident_id] = updated
            self._record_event(
                incident_id,
                "incident.caller_reported.updated",
                {"fields": list(supplied)},
                now=now,
            )
            return updated

    async def append_final_turn(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        role: str,
        content: str,
    ) -> ConversationTurn:
        key = (incident_id, require_text(idempotency_key, "idempotency_key"))
        role = require_text(role, "role")
        if role not in {"caller", "agent"}:
            raise ValueError("role must be caller or agent")
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        if role == "agent":
            content = require_text(content, "content")
        async with self._lock:
            require_status_active(self._incident(incident_id))
            existing = self._turns.get(key)
            if existing:
                if (existing.role, existing.content) != (role, content):
                    raise ConflictError("idempotency key was reused with a different turn")
                return existing
            turn = ConversationTurn(uuid4(), incident_id, key[1], role, content, self._now())
            self._turns[key] = turn
            self._record_event(
                incident_id,
                "conversation_turn.final",
                {"turn_id": str(turn.id), "role": role},
                now=turn.created_at,
            )
            return turn

    async def list_final_turns(
        self, incident_id: UUID
    ) -> Sequence[ConversationTurn]:
        async with self._lock:
            self._incident(incident_id)
            rows = [turn for turn in self._turns.values() if turn.incident_id == incident_id]
            return tuple(sorted(rows, key=lambda row: (row.created_at, str(row.id))))

    async def reserve_action(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        action_type: str,
        details: Mapping[str, Any] | None = None,
    ) -> Action:
        key = (incident_id, require_text(idempotency_key, "idempotency_key"))
        action_type = require_text(action_type, "action_type")
        safe_details = dict(details or {})
        async with self._lock:
            require_status_active(self._incident(incident_id))
            existing = self._actions.get(key)
            if existing:
                if existing.action_type != action_type or dict(existing.details) != safe_details:
                    raise ConflictError("idempotency key was reused with a different action")
                return existing
            action = Action(
                uuid4(), incident_id, key[1], action_type, safe_details,
                ActionStatus.RESERVED, None, self._now(), None, None,
            )
            self._actions[key] = action
            self._record_event(
                incident_id,
                "agent_action.reserved",
                {"action_id": str(action.id), "action_type": action_type},
                now=action.created_at,
            )
            return action

    async def complete_action(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        result: Mapping[str, Any] | None = None,
        allow_terminal: bool = False,
    ) -> Action:
        key = (incident_id, require_text(idempotency_key, "idempotency_key"))
        safe_result = dict(result or {})
        async with self._lock:
            incident = self._incident(incident_id)
            if not allow_terminal:
                require_status_active(incident)
            action = self._actions.get(key)
            if action is None:
                raise NotFoundError("reserved action was not found")
            if (
                incident.status is not IncidentStatus.ACTIVE
                and (not allow_terminal or action.action_type != "stop_agent")
            ):
                raise TerminalIncidentError(
                    "only stop_agent audit actions may finalize after termination"
                )
            if action.status is ActionStatus.COMPLETED:
                if dict(action.result or {}) != safe_result:
                    raise ConflictError("completed action result cannot be changed")
                return action
            if action.status in {ActionStatus.CANCELLED, ActionStatus.FAILED}:
                raise ConflictError(f"{action.status.value} action cannot be completed")
            now = self._now()
            completed = replace(
                action,
                status=ActionStatus.COMPLETED,
                result=safe_result,
                completed_at=now,
            )
            self._actions[key] = completed
            self._record_event(
                incident_id,
                "agent_action.completed",
                {"action_id": str(action.id), "action_type": action.action_type},
                now=now,
            )
            return completed

    async def fail_action(
        self,
        incident_id: UUID,
        *,
        idempotency_key: str,
        result: Mapping[str, Any] | None = None,
        allow_terminal: bool = False,
    ) -> Action:
        key = (incident_id, require_text(idempotency_key, "idempotency_key"))
        safe_result = dict(result or {})
        async with self._lock:
            incident = self._incident(incident_id)
            if not allow_terminal:
                require_status_active(incident)
            action = self._actions.get(key)
            if action is None:
                raise NotFoundError("reserved action was not found")
            if (
                incident.status is not IncidentStatus.ACTIVE
                and (not allow_terminal or action.action_type != "stop_agent")
            ):
                raise TerminalIncidentError(
                    "only stop_agent audit actions may finalize after termination"
                )
            if action.status is ActionStatus.FAILED:
                if dict(action.result or {}) != safe_result:
                    raise ConflictError("failed action result cannot be changed")
                return action
            if action.status is not ActionStatus.RESERVED:
                raise ConflictError(f"{action.status.value} action cannot be failed")
            now = self._now()
            failed = replace(
                action,
                status=ActionStatus.FAILED,
                result=safe_result,
                completed_at=now,
            )
            self._actions[key] = failed
            self._record_event(
                incident_id,
                "agent_action.failed",
                {"action_id": str(action.id), "action_type": action.action_type},
                now=now,
            )
            return failed

    async def cancel_action(
        self, incident_id: UUID, *, idempotency_key: str
    ) -> Action:
        key = (incident_id, require_text(idempotency_key, "idempotency_key"))
        async with self._lock:
            require_status_active(self._incident(incident_id))
            action = self._actions.get(key)
            if action is None:
                raise NotFoundError("reserved action was not found")
            if action.status is ActionStatus.CANCELLED:
                return action
            if action.status in {ActionStatus.COMPLETED, ActionStatus.FAILED}:
                raise ConflictError(f"{action.status.value} action cannot be cancelled")
            now = self._now()
            cancelled = replace(
                action, status=ActionStatus.CANCELLED, cancelled_at=now
            )
            self._actions[key] = cancelled
            self._record_event(
                incident_id,
                "agent_action.cancelled",
                {"action_id": str(action.id), "action_type": action.action_type},
                now=now,
            )
            return cancelled

    async def list_actions(self, incident_id: UUID) -> Sequence[Action]:
        async with self._lock:
            self._incident(incident_id)
            rows = [action for action in self._actions.values() if action.incident_id == incident_id]
            return tuple(sorted(rows, key=lambda row: (row.created_at, str(row.id))))

    async def start_retrieval(
        self, incident_id: UUID, *, attempt: int, expected_version: int
    ) -> tuple[RetrievalAttempt, Incident]:
        if attempt < 1:
            raise ValueError("attempt must be positive")
        key = (incident_id, attempt)
        async with self._lock:
            incident = self._incident(incident_id)
            require_status_active(incident)
            existing = self._retrievals.get(key)
            if existing:
                return existing, incident
            if incident.sop_id is not None:
                raise ImmutableSopLockError("incident already has an SOP lock")
            self._check_version(incident, expected_version)
            now = self._now()
            retrieval = RetrievalAttempt(
                uuid4(), incident_id, attempt, RetrievalStatus.STARTED, None, now, None
            )
            updated = replace(incident, version=incident.version + 1, updated_at=now)
            self._retrievals[key] = retrieval
            self._incidents[incident_id] = updated
            self._record_event(
                incident_id,
                "retrieval.started",
                {"retrieval_id": str(retrieval.id), "attempt": attempt},
                now=now,
            )
            return retrieval, updated

    async def complete_retrieval(
        self,
        incident_id: UUID,
        *,
        attempt: int,
        expected_version: int,
        sop_id: str,
    ) -> tuple[RetrievalAttempt, Incident]:
        sop_id = require_text(sop_id, "sop_id")
        key = (incident_id, attempt)
        async with self._lock:
            incident = self._incident(incident_id)
            require_status_active(incident)
            retrieval = self._retrievals.get(key)
            if retrieval is None:
                raise NotFoundError("retrieval attempt was not found")
            if retrieval.status is RetrievalStatus.COMPLETED:
                if retrieval.selected_sop_id != sop_id:
                    raise ImmutableSopLockError("retrieval SOP cannot be changed")
                return retrieval, incident
            if incident.sop_id is not None:
                raise ImmutableSopLockError("incident already has an SOP lock")
            self._check_version(incident, expected_version)
            now = self._now()
            completed = replace(
                retrieval,
                status=RetrievalStatus.COMPLETED,
                selected_sop_id=sop_id,
                completed_at=now,
            )
            updated = replace(
                incident, sop_id=sop_id, version=incident.version + 1, updated_at=now
            )
            self._retrievals[key] = completed
            self._incidents[incident_id] = updated
            self._record_event(
                incident_id,
                "retrieval.completed",
                {
                    "retrieval_id": str(retrieval.id),
                    "attempt": attempt,
                    "sop_id": sop_id,
                },
                now=now,
            )
            return completed, updated

    async def list_retrieval_attempts(
        self, incident_id: UUID
    ) -> Sequence[RetrievalAttempt]:
        async with self._lock:
            self._incident(incident_id)
            rows = [
                retrieval
                for retrieval in self._retrievals.values()
                if retrieval.incident_id == incident_id
            ]
            return tuple(sorted(rows, key=lambda row: row.attempt))

    async def append_event(
        self,
        incident_id: UUID,
        *,
        event_type: str,
        data: Mapping[str, Any] | None = None,
    ) -> IncidentEvent:
        event_type = require_text(event_type, "event_type")
        async with self._lock:
            self._incident(incident_id)
            return self._record_event(incident_id, event_type, data)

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
    ) -> Incident:
        changes = {
            "latitude": latitude,
            "longitude": longitude,
            "geocoded_address": geocoded_address,
            "normalized_location": normalized_location,
            "location_status": location_status,
            "location_source": location_source,
        }
        supplied = {key: value for key, value in changes.items() if value is not UNSET}
        async with self._lock:
            incident = self._incident(incident_id)
            require_status_active(incident)
            self._check_version(incident, expected_version)
            if not supplied:
                return incident
            now = self._now()
            updated = replace(
                incident,
                **supplied,
                version=incident.version + 1,
                updated_at=now,
            )
            self._incidents[incident_id] = updated
            self._record_event(
                incident_id,
                "incident.location.updated",
                {"fields": list(supplied), "status": updated.location_status},
                now=now,
            )
            return updated

    async def list_events(
        self, incident_id: UUID, *, after_id: int = 0, limit: int = 100
    ) -> Sequence[IncidentEvent]:
        require_limit(limit, maximum=500)
        if after_id < 0:
            raise ValueError("after_id must not be negative")
        async with self._lock:
            self._incident(incident_id)
            return tuple(
                event
                for event in self._events
                if event.incident_id == incident_id and event.id > after_id
            )[:limit]

    async def list_global_events(
        self, *, after_id: int = 0, limit: int = 100
    ) -> Sequence[IncidentEvent]:
        require_limit(limit, maximum=500)
        if after_id < 0:
            raise ValueError("after_id must not be negative")
        async with self._lock:
            start = bisect_right(self._event_ids, after_id)
            return tuple(self._events[start : start + limit])

    async def _terminate(
        self,
        incident_id: UUID,
        status: IncidentStatus,
        expected_version: int,
        closure_reason: str,
    ) -> Incident:
        closure_reason = require_text(closure_reason, "closure_reason")
        async with self._lock:
            incident = self._incident(incident_id)
            if incident.status is status:
                if incident.closure_reason != closure_reason:
                    raise ConflictError("terminal incident closure reason cannot be changed")
                return incident
            if incident.status is not IncidentStatus.ACTIVE:
                raise TerminalIncidentError(f"incident {incident_id} is {incident.status}")
            self._check_version(incident, expected_version)
            now = self._now()
            revoked = 0
            for credential_id, (grant, digest) in tuple(self._credentials.items()):
                if grant.incident_id == incident_id and grant.revoked_at is None:
                    self._credentials[credential_id] = (
                        replace(grant, revoked_at=now),
                        digest,
                    )
                    revoked += 1
            updated = replace(
                incident,
                status=status,
                closure_reason=closure_reason,
                version=incident.version + 1,
                updated_at=now,
            )
            self._incidents[incident_id] = updated
            self._record_event(
                incident_id,
                f"incident.{status.value}",
                {
                    "credentials_revoked": revoked,
                    "closure_reason": closure_reason,
                },
                now=now,
            )
            return updated

    async def close_incident(
        self, incident_id: UUID, *, expected_version: int, closure_reason: str
    ) -> Incident:
        return await self._terminate(
            incident_id, IncidentStatus.CLOSED, expected_version, closure_reason
        )

    async def kill_incident(
        self, incident_id: UUID, *, expected_version: int, closure_reason: str
    ) -> Incident:
        return await self._terminate(
            incident_id, IncidentStatus.KILLED, expected_version, closure_reason
        )

    async def list_active(self, *, limit: int = 5) -> Sequence[Incident]:
        require_limit(limit, maximum=5)
        now = self._now()
        async with self._lock:
            rows = [
                row
                for row in self._incidents.values()
                if row.status is IncidentStatus.ACTIVE and row.expires_at > now
            ]
            return tuple(
                sorted(rows, key=lambda row: (row.created_at, str(row.id)), reverse=True)[
                    :limit
                ]
            )

    async def list_recent(self, *, limit: int = 5) -> Sequence[Incident]:
        require_limit(limit, maximum=self._dashboard_max_limit)
        now = self._now()
        async with self._lock:
            return tuple(
                sorted(
                    (row for row in self._incidents.values() if row.expires_at > now),
                    key=lambda row: (row.created_at, str(row.id)),
                    reverse=True,
                )[:limit]
            )

    async def purge_expired(self) -> int:
        now = self._now()
        async with self._lock:
            expired = {
                incident_id
                for incident_id, incident in self._incidents.items()
                if incident.expires_at <= now
            }
            for incident_id in expired:
                del self._incidents[incident_id]
            self._turns = {
                key: value for key, value in self._turns.items() if key[0] not in expired
            }
            self._retrievals = {
                key: value for key, value in self._retrievals.items() if key[0] not in expired
            }
            self._actions = {
                key: value for key, value in self._actions.items() if key[0] not in expired
            }
            self._events = [event for event in self._events if event.incident_id not in expired]
            self._event_ids = [event.id for event in self._events]
            self._credentials = {
                key: value
                for key, value in self._credentials.items()
                if value[0].incident_id not in expired
            }
            return len(expired)

    async def create_credential(
        self, incident_id: UUID, *, scope: str, ttl: timedelta
    ) -> CredentialIssue:
        scope = require_text(scope, "scope")
        if ttl <= timedelta(0):
            raise ValueError("ttl must be positive")
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).digest()
        async with self._lock:
            incident = self._incident(incident_id)
            require_status_active(incident)
            now = self._now()
            expires_at = min(now + ttl, incident.expires_at)
            if expires_at <= now:
                raise TerminalIncidentError("incident has expired")
            grant = CredentialGrant(uuid4(), incident_id, scope, expires_at, None, now)
            self._credentials[grant.id] = (grant, digest)
            self._record_event(
                incident_id,
                "credential.created",
                {"credential_id": str(grant.id), "scope": scope},
                now=now,
            )
            return CredentialIssue(token, grant)

    async def validate_credential(
        self, token: str, *, incident_id: UUID, scope: str
    ) -> CredentialGrant | None:
        digest = hashlib.sha256(token.encode()).digest()
        now = self._now()
        async with self._lock:
            incident = self._incidents.get(incident_id)
            if (
                incident is None
                or incident.status is not IncidentStatus.ACTIVE
                or incident.expires_at <= now
            ):
                return None
            for grant, stored_digest in self._credentials.values():
                if not hmac.compare_digest(stored_digest, digest):
                    continue
                if (
                    grant.incident_id == incident_id
                    and grant.scope == scope
                    and grant.revoked_at is None
                    and grant.expires_at > now
                ):
                    return grant
                return None
            return None

    async def revoke_credential(
        self, credential_id: UUID, *, incident_id: UUID
    ) -> bool:
        async with self._lock:
            stored = self._credentials.get(credential_id)
            if stored is None or stored[0].incident_id != incident_id:
                return False
            grant, digest = stored
            if grant.revoked_at is None:
                now = self._now()
                grant = replace(grant, revoked_at=now)
                self._credentials[credential_id] = (grant, digest)
                self._record_event(
                    incident_id,
                    "credential.revoked",
                    {"credential_id": str(credential_id), "scope": grant.scope},
                    now=now,
                )
            return True

    async def consume_credential(
        self, token: str, *, incident_id: UUID, scope: str
    ) -> CredentialGrant | None:
        digest = hashlib.sha256(token.encode()).digest()
        now = self._now()
        async with self._lock:
            incident = self._incidents.get(incident_id)
            if (
                incident is None
                or incident.status is not IncidentStatus.ACTIVE
                or incident.expires_at <= now
            ):
                return None
            for credential_id, (grant, stored_digest) in self._credentials.items():
                if not hmac.compare_digest(stored_digest, digest):
                    continue
                if (
                    grant.incident_id != incident_id
                    or grant.scope != scope
                    or grant.revoked_at is not None
                    or grant.expires_at <= now
                ):
                    return None
                consumed = replace(grant, revoked_at=now)
                self._credentials[credential_id] = (consumed, stored_digest)
                self._record_event(
                    incident_id,
                    "credential.consumed",
                    {"credential_id": str(credential_id), "scope": scope},
                    now=now,
                )
                return consumed
            return None
