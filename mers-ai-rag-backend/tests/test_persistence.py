from datetime import UTC, datetime, timedelta

import pytest

from persistence import (
    ActionStatus,
    ArchivePersistenceUnavailableError,
    ConflictError,
    ImmutableSopLockError,
    InMemoryIncidentRepository,
    NotFoundError,
    PersistenceUnavailableError,
    TerminalIncidentError,
    VersionConflictError,
)
from persistence.archive import PsycopgIncidentArchiveRepository


class Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 7, 17, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, delta: timedelta) -> None:
        self.value += delta


CONSENT_ACCEPTED_AT = datetime(2026, 7, 17, 8, 59, tzinfo=UTC)


async def create_incident(repository, **kwargs):
    return await repository.create_incident(
        language=kwargs.pop("language", "en"),
        consent_version=kwargs.pop("consent_version", "training-v1"),
        consent_accepted_at=kwargs.pop("consent_accepted_at", CONSENT_ACCEPTED_AT),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_incident_creation_requires_valid_language_and_consent_metadata():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(
        repository,
        language="ms",
        consent_version="  training-v2  ",
    )

    assert incident.language == "ms"
    assert incident.consent_version == "training-v2"
    assert incident.consent_accepted_at == CONSENT_ACCEPTED_AT
    assert incident.closure_reason is None
    assert incident.expires_at - incident.created_at == timedelta(hours=24)

    with pytest.raises(ValueError):
        await create_incident(repository, language="fr")
    with pytest.raises(ValueError):
        await create_incident(repository, consent_version="  ")
    with pytest.raises(ValueError):
        await create_incident(
            repository,
            consent_accepted_at=datetime(2026, 7, 17, 8, 59),
        )


@pytest.mark.asyncio
async def test_final_turn_and_action_idempotency_rejects_changed_payloads():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(repository)

    first_turn = await repository.append_final_turn(
        incident.id,
        idempotency_key="turn-1",
        role="caller",
        content="There is smoke upstairs.",
    )
    duplicate_turn = await repository.append_final_turn(
        incident.id,
        idempotency_key="turn-1",
        role="caller",
        content="There is smoke upstairs.",
    )
    assert duplicate_turn.id == first_turn.id
    with pytest.raises(ConflictError):
        await repository.append_final_turn(
            incident.id,
            idempotency_key="turn-1",
            role="caller",
            content="A different final transcript.",
        )

    reserved = await repository.reserve_action(
        incident.id,
        idempotency_key="action-1",
        action_type="dispatch_unit",
        details={"unit": "fire"},
    )
    duplicate_reservation = await repository.reserve_action(
        incident.id,
        idempotency_key="action-1",
        action_type="dispatch_unit",
        details={"unit": "fire"},
    )
    assert duplicate_reservation.id == reserved.id
    completed = await repository.complete_action(
        incident.id, idempotency_key="action-1", result={"accepted": True}
    )
    duplicate_completion = await repository.complete_action(
        incident.id, idempotency_key="action-1", result={"accepted": True}
    )
    assert duplicate_completion.id == completed.id
    events = await repository.list_events(incident.id)
    assert sum(event.event_type == "conversation_turn.final" for event in events) == 1
    assert sum(event.event_type == "agent_action.reserved" for event in events) == 1
    assert sum(event.event_type == "agent_action.completed" for event in events) == 1
    with pytest.raises(ConflictError):
        await repository.complete_action(
            incident.id, idempotency_key="action-1", result={"accepted": False}
        )


@pytest.mark.asyncio
async def test_retrieval_cas_and_sop_lock_are_immutable():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(repository)

    first_attempt, after_start = await repository.start_retrieval(
        incident.id, attempt=1, expected_version=incident.version
    )
    duplicate, unchanged = await repository.start_retrieval(
        incident.id, attempt=1, expected_version=incident.version
    )
    assert duplicate.id == first_attempt.id
    assert unchanged.version == after_start.version

    second_attempt, after_second_start = await repository.start_retrieval(
        incident.id, attempt=2, expected_version=after_start.version
    )
    assert second_attempt.attempt == 2
    with pytest.raises(VersionConflictError):
        await repository.complete_retrieval(
            incident.id,
            attempt=1,
            expected_version=after_start.version,
            sop_id="FIRE-001",
        )

    completed, locked = await repository.complete_retrieval(
        incident.id,
        attempt=2,
        expected_version=after_second_start.version,
        sop_id="FIRE-001",
    )
    assert completed.selected_sop_id == locked.sop_id == "FIRE-001"
    with pytest.raises(ImmutableSopLockError):
        await repository.complete_retrieval(
            incident.id,
            attempt=2,
            expected_version=locked.version,
            sop_id="FIRE-002",
        )
    with pytest.raises(ImmutableSopLockError):
        await repository.start_retrieval(
            incident.id, attempt=3, expected_version=locked.version
        )


@pytest.mark.asyncio
async def test_late_action_and_retrieval_results_are_rejected_after_terminal_state():
    repository = InMemoryIncidentRepository()
    action_incident = await create_incident(repository)
    await repository.reserve_action(
        action_incident.id,
        idempotency_key="dispatch-1",
        action_type="dispatch_unit",
    )
    await repository.kill_incident(
        action_incident.id,
        expected_version=action_incident.version,
        closure_reason="dispatcher_killed",
    )
    with pytest.raises(TerminalIncidentError):
        await repository.complete_action(
            action_incident.id,
            idempotency_key="dispatch-1",
            result={"accepted": True},
        )

    retrieval_incident = await create_incident(repository)
    _, started = await repository.start_retrieval(
        retrieval_incident.id, attempt=1, expected_version=retrieval_incident.version
    )
    await repository.close_incident(
        retrieval_incident.id,
        expected_version=started.version,
        closure_reason="assignment_complete",
    )
    with pytest.raises(TerminalIncidentError):
        await repository.complete_retrieval(
            retrieval_incident.id,
            attempt=1,
            expected_version=started.version,
            sop_id="MED-001",
        )


@pytest.mark.asyncio
async def test_events_have_durable_monotonic_cursors_and_replay_in_order():
    repository = InMemoryIncidentRepository()
    first_incident = await create_incident(repository)
    second_incident = await create_incident(repository)

    created = await repository.list_global_events()
    first = await repository.append_event(first_incident.id, event_type="custom.first")
    other = await repository.append_event(second_incident.id, event_type="custom.other")
    second = await repository.append_event(
        first_incident.id, event_type="custom.second", data={"turn": 1}
    )
    third = await repository.append_event(
        first_incident.id, event_type="custom.third", data={"action": 1}
    )

    assert [event.event_type for event in created] == [
        "incident.created",
        "incident.created",
    ]
    assert first.id < other.id < second.id < third.id
    page = await repository.list_events(
        first_incident.id, after_id=created[0].id, limit=2
    )
    replay = await repository.list_events(
        first_incident.id, after_id=page[-1].id, limit=2
    )
    assert [event.id for event in page] == [first.id, second.id]
    assert [event.id for event in replay] == [third.id]
    global_replay = await repository.list_global_events(after_id=other.id)
    assert [event.id for event in global_replay] == [second.id, third.id]


@pytest.mark.asyncio
async def test_get_and_patch_caller_reported_fields_use_cas_without_normalization():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(
        repository,
        caller_reported_name="  Original Name  ",
        caller_reported_location="Old location",
        caller_reported_callback="0123",
    )

    assert await repository.get_incident(incident.id) == incident
    patched = await repository.patch_caller_reported(
        incident.id,
        expected_version=incident.version,
        caller_reported_name="  Caller Spelling  ",
        caller_reported_callback=None,
    )
    assert patched.caller_reported_name == "  Caller Spelling  "
    assert patched.caller_reported_location == "Old location"
    assert patched.caller_reported_callback is None
    assert patched.version == incident.version + 1
    with pytest.raises(VersionConflictError):
        await repository.patch_caller_reported(
            incident.id,
            expected_version=incident.version,
            caller_reported_location="Late write",
        )


@pytest.mark.asyncio
async def test_orchestration_lists_final_records_and_action_cancellation():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(repository)
    first_turn = await repository.append_final_turn(
        incident.id, idempotency_key="turn-1", role="caller", content="Help"
    )
    second_turn = await repository.append_final_turn(
        incident.id, idempotency_key="turn-2", role="agent", content="Responding"
    )
    action = await repository.reserve_action(
        incident.id, idempotency_key="action-1", action_type="dispatch_unit"
    )
    cancelled = await repository.cancel_action(
        incident.id, idempotency_key="action-1"
    )
    duplicate = await repository.cancel_action(
        incident.id, idempotency_key="action-1"
    )
    _, after_first = await repository.start_retrieval(
        incident.id, attempt=1, expected_version=incident.version
    )
    _, after_second = await repository.start_retrieval(
        incident.id, attempt=2, expected_version=after_first.version
    )

    assert {turn.id for turn in await repository.list_final_turns(incident.id)} == {
        first_turn.id,
        second_turn.id,
    }
    assert [row.id for row in await repository.list_actions(incident.id)] == [action.id]
    assert cancelled.status is ActionStatus.CANCELLED
    assert duplicate.id == cancelled.id
    assert cancelled.cancelled_at is not None
    events = await repository.list_events(incident.id)
    assert sum(event.event_type == "agent_action.cancelled" for event in events) == 1
    assert [row.attempt for row in await repository.list_retrieval_attempts(incident.id)] == [
        1,
        2,
    ]
    assert after_second.version == incident.version + 2
    with pytest.raises(ConflictError):
        await repository.complete_action(
            incident.id, idempotency_key="action-1", result={"accepted": True}
        )


@pytest.mark.asyncio
async def test_recent_dashboard_limit_is_configurable_but_active_stays_capped_at_five():
    repository = InMemoryIncidentRepository(dashboard_max_limit=12)
    for _ in range(8):
        await create_incident(repository)

    assert len(await repository.list_recent(limit=8)) == 8
    with pytest.raises(ValueError):
        await repository.list_recent(limit=13)
    assert len(await repository.list_active(limit=5)) == 5
    with pytest.raises(ValueError):
        await repository.list_active(limit=6)


@pytest.mark.asyncio
async def test_terminal_transition_revokes_all_credentials_and_emits_one_event():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(repository)
    first = await repository.create_credential(
        incident.id, scope="voice:stream", ttl=timedelta(hours=1)
    )
    second = await repository.create_credential(
        incident.id, scope="voice:control", ttl=timedelta(hours=1)
    )

    closed = await repository.close_incident(
        incident.id,
        expected_version=incident.version,
        closure_reason="caller_ended",
    )
    assert closed.status.value == "closed"
    assert closed.closure_reason == "caller_ended"
    duplicate = await repository.close_incident(
        incident.id,
        expected_version=incident.version,
        closure_reason="caller_ended",
    )
    assert duplicate == closed
    with pytest.raises(ConflictError):
        await repository.close_incident(
            incident.id,
            expected_version=incident.version,
            closure_reason="different_reason",
        )
    assert await repository.validate_credential(
        first.token, incident_id=incident.id, scope="voice:stream"
    ) is None
    assert await repository.validate_credential(
        second.token, incident_id=incident.id, scope="voice:control"
    ) is None
    grants = [stored[0] for stored in repository._credentials.values()]
    assert all(grant.revoked_at is not None for grant in grants)
    events = await repository.list_events(incident.id)
    closed_events = [event for event in events if event.event_type == "incident.closed"]
    assert len(closed_events) == 1
    assert closed_events[0].data == {
        "credentials_revoked": 2,
        "closure_reason": "caller_ended",
    }


@pytest.mark.asyncio
async def test_credentials_are_digest_only_scoped_revocable_and_incident_bound():
    clock = Clock()
    repository = InMemoryIncidentRepository(clock=clock)
    incident = await create_incident(repository)
    other_incident = await create_incident(repository)

    issued = await repository.create_credential(
        incident.id, scope="voice:stream", ttl=timedelta(hours=1)
    )
    stored_digest = repository._credentials[issued.grant.id][1]
    assert isinstance(stored_digest, bytes)
    assert issued.token.encode() != stored_digest
    assert issued.token not in repr(repository._credentials)
    assert await repository.validate_credential(
        issued.token, incident_id=incident.id, scope="voice:stream"
    ) == issued.grant
    assert await repository.validate_credential(
        issued.token, incident_id=incident.id, scope="voice:admin"
    ) is None
    assert await repository.validate_credential(
        issued.token, incident_id=other_incident.id, scope="voice:stream"
    ) is None
    assert not await repository.revoke_credential(
        issued.grant.id, incident_id=other_incident.id
    )
    assert await repository.revoke_credential(
        issued.grant.id, incident_id=incident.id
    )
    assert await repository.validate_credential(
        issued.token, incident_id=incident.id, scope="voice:stream"
    ) is None


@pytest.mark.asyncio
async def test_consumed_memory_credential_returns_the_revoked_grant():
    repository = InMemoryIncidentRepository()
    incident = await create_incident(repository)
    issued = await repository.create_credential(
        incident.id, scope="audio", ttl=timedelta(minutes=1)
    )

    consumed = await repository.consume_credential(
        issued.token, incident_id=incident.id, scope="audio"
    )

    assert consumed is not None
    assert consumed.revoked_at is not None
    assert await repository.consume_credential(
        issued.token, incident_id=incident.id, scope="audio"
    ) is None


@pytest.mark.asyncio
async def test_archive_connection_failures_are_bounded_and_sanitized(monkeypatch):
    async def fail_connect(*args, **kwargs):
        assert kwargs["connect_timeout"] == 5
        raise psycopg.OperationalError("sensitive archive connection detail")

    monkeypatch.setattr(psycopg.AsyncConnection, "connect", fail_connect)
    repository = PsycopgIncidentArchiveRepository(
        "postgresql://user:password@archive.invalid/postgres"
    )

    with pytest.raises(
        ArchivePersistenceUnavailableError,
        match="Incident archive storage is unavailable",
    ) as caught:
        await repository.purge_expired()

    assert "sensitive" not in str(caught.value)


@pytest.mark.asyncio
async def test_credentials_expire_and_never_outlive_incident():
    clock = Clock()
    repository = InMemoryIncidentRepository(clock=clock)
    incident = await create_incident(repository)
    issued = await repository.create_credential(
        incident.id, scope="voice:stream", ttl=timedelta(days=7)
    )

    assert issued.grant.expires_at == incident.expires_at
    clock.advance(timedelta(hours=24))
    assert await repository.validate_credential(
        issued.token, incident_id=incident.id, scope="voice:stream"
    ) is None


@pytest.mark.asyncio
async def test_incidents_expire_at_24_hours_and_purge_cascades():
    clock = Clock()
    repository = InMemoryIncidentRepository(clock=clock)
    incident = await create_incident(
        repository,
        caller_reported_name="A caller",
        caller_reported_location="Reported location",
        caller_reported_callback="Reported callback",
    )
    await repository.append_final_turn(
        incident.id,
        idempotency_key="turn-1",
        role="caller",
        content="Help.",
    )
    await repository.append_event(incident.id, event_type="turn.final")
    await repository.create_credential(
        incident.id, scope="voice:stream", ttl=timedelta(hours=1)
    )

    assert incident.expires_at - incident.created_at == timedelta(hours=24)
    clock.advance(timedelta(hours=23, minutes=59, seconds=59))
    assert await repository.purge_expired() == 0
    clock.advance(timedelta(seconds=1))
    assert await repository.purge_expired() == 1
    assert await repository.list_recent() == ()
    with pytest.raises(NotFoundError):
        await repository.list_events(incident.id)
    assert repository._turns == {}
    assert repository._events == []
    assert repository._credentials == {}
