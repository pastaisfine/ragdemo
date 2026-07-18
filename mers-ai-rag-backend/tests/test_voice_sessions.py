import asyncio
import time
from datetime import timedelta

import pytest

from voice.models import RetrievalStatus, SessionStatus, TranscriptPurpose, TranscriptRequest
from voice.session_manager import (
    GREETING,
    SessionConflictError,
    VoiceSessionManager,
    utc_now,
)


def _bundle(query: str) -> dict:
    return {
        "query": query,
        "normalized_query": query.lower(),
        "best_match": {
            "sop_id": "MED-CARDIAC-ARREST-001",
            "skill_name": "Adult Cardiac Arrest / Not Breathing",
            "emergency_type": "medical",
            "priority_level": "P1",
            "full_sop_ref": "MED-001-CARDIAC-ARREST.md",
        },
        "all_matches": [],
        "lexical_matches": [],
        "lexical_top_id": "MED-CARDIAC-ARREST-001",
        "lexical_ambiguous": False,
        "full_sop": "# MED-001\nGrounded protocol.",
        "retrieval_method": "agreement_gated_hybrid",
        "retrieval_ms": 1.0,
    }


def _strong_retriever(query: str, request_id: str | None):
    del request_id
    return _bundle(query), {
        "confidence": "strong",
        "should_generate": True,
        "reason": "Sources agree.",
        "reason_code": "source_agreement",
    }


@pytest.mark.asyncio
async def test_session_creation_emits_one_greeting_and_rejects_second_session():
    manager = VoiceSessionManager(retriever=_strong_retriever)
    queue = await manager.subscribe()
    await queue.get()

    created = await manager.create_session()
    event = await queue.get()
    snapshot = await manager.get_snapshot(created.session_id)

    assert event.type == "session.connected"
    assert snapshot is not None
    assert snapshot.transcript_entries[0].text == GREETING
    assert snapshot.transcript_entries[0].role == "agent"
    with pytest.raises(SessionConflictError):
        await manager.create_session()


@pytest.mark.asyncio
async def test_partial_is_ephemeral_and_final_triggers_exactly_one_retrieval():
    calls = []

    def retriever(query: str, request_id: str | None):
        calls.append((query, request_id))
        return _strong_retriever(query, request_id)

    manager = VoiceSessionManager(retriever=retriever)
    created = await manager.create_session()
    partial = TranscriptRequest(
        text="My father collapsed and he is",
        final=False,
        purpose=TranscriptPurpose.EMERGENCY,
        turn_id="caller-1",
    )
    final = TranscriptRequest(
        text="My father collapsed and he is not breathing.",
        final=True,
        purpose=TranscriptPurpose.EMERGENCY,
        turn_id="caller-1",
    )

    await manager.submit_transcript(created.session_id, partial)
    partial_snapshot = await manager.get_snapshot(created.session_id)
    accepted = await manager.submit_transcript(created.session_id, final)
    duplicate = await manager.submit_transcript(created.session_id, final)
    await manager.wait_for_retrieval(created.session_id)
    snapshot = await manager.get_snapshot(created.session_id)

    assert partial_snapshot.partial_transcript.text.endswith("he is")
    assert accepted.retrieval_started is True
    assert duplicate.duplicate is True
    assert len(calls) == 1
    assert snapshot.partial_transcript is None
    assert len(snapshot.transcript_entries) == 2
    assert snapshot.retrieval_status == RetrievalStatus.LOCKED
    assert snapshot.locked_sop.sop_id == "MED-CARDIAC-ARREST-001"


@pytest.mark.asyncio
async def test_later_turns_and_caller_details_do_not_rerun_locked_retrieval():
    calls = []

    def retriever(query: str, request_id: str | None):
        calls.append(query)
        return _strong_retriever(query, request_id)

    manager = VoiceSessionManager(retriever=retriever)
    created = await manager.create_session()
    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="My father collapsed and he is not breathing.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
        ),
    )
    await manager.wait_for_retrieval(created.session_id)
    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="My name is Ahmad.",
            final=True,
            purpose=TranscriptPurpose.CALLER_DETAIL,
        ),
    )
    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="He is still not breathing.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
        ),
    )

    assert calls == ["My father collapsed and he is not breathing."]


@pytest.mark.asyncio
async def test_weak_result_allows_one_explicit_clarification_retry():
    calls = []

    def retriever(query: str, request_id: str | None):
        calls.append(query)
        if len(calls) == 1:
            return _bundle(query), {
                "confidence": "weak",
                "should_generate": False,
                "reason": "Required breathing evidence is missing.",
                "reason_code": "required_signal_missing",
            }
        return _strong_retriever(query, request_id)

    manager = VoiceSessionManager(retriever=retriever)
    created = await manager.create_session()
    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="My father collapsed.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
        ),
    )
    await manager.wait_for_retrieval(created.session_id)
    weak_snapshot = await manager.get_snapshot(created.session_id)

    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="He is not breathing.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY_CLARIFICATION,
        ),
    )
    await manager.wait_for_retrieval(created.session_id)
    final_snapshot = await manager.get_snapshot(created.session_id)

    assert weak_snapshot.retrieval_status == RetrievalStatus.WEAK
    assert weak_snapshot.locked_sop is None
    assert calls == ["My father collapsed.", "He is not breathing."]
    assert final_snapshot.retrieval_attempts == 2
    assert final_snapshot.retrieval_status == RetrievalStatus.LOCKED


@pytest.mark.asyncio
async def test_timeout_closes_retrieval_without_sop():
    def slow_retriever(query: str, request_id: str | None):
        del query, request_id
        time.sleep(0.1)
        return _strong_retriever("late", None)

    manager = VoiceSessionManager(
        retriever=slow_retriever, retrieval_timeout_seconds=0.01
    )
    created = await manager.create_session()
    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="My father collapsed and he is not breathing.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
        ),
    )
    await manager.wait_for_retrieval(created.session_id)
    snapshot = await manager.get_snapshot(created.session_id)

    assert snapshot.retrieval_status == RetrievalStatus.TIMED_OUT
    assert snapshot.locked_sop is None
    assert snapshot.error == "SOP retrieval timed out."


@pytest.mark.asyncio
async def test_ending_session_ignores_late_retrieval_result():
    def slow_retriever(query: str, request_id: str | None):
        time.sleep(0.05)
        return _strong_retriever(query, request_id)

    manager = VoiceSessionManager(retriever=slow_retriever)
    created = await manager.create_session()
    await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="My father collapsed and he is not breathing.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
        ),
    )
    ended = await manager.end_session(created.session_id)
    await asyncio.sleep(0.08)
    snapshot = await manager.get_snapshot(created.session_id)

    assert ended.status == SessionStatus.ENDED
    assert snapshot.status == SessionStatus.ENDED
    assert snapshot.locked_sop is None


@pytest.mark.asyncio
async def test_idle_session_expires_and_retains_snapshot():
    manager = VoiceSessionManager(
        retriever=_strong_retriever, idle_timeout=timedelta(minutes=30)
    )
    created = await manager.create_session()
    snapshot = await manager.get_snapshot(created.session_id)

    expired = await manager.expire_idle(
        now=snapshot.last_activity_at + timedelta(minutes=31)
    )
    retained = await manager.get_snapshot(created.session_id)

    assert expired is True
    assert retained.status == SessionStatus.EXPIRED
    assert retained.ended_at is not None


@pytest.mark.asyncio
async def test_subscriber_receives_ordered_snapshot_and_session_events():
    manager = VoiceSessionManager(retriever=_strong_retriever)
    queue = await manager.subscribe()
    initial = await queue.get()
    await manager.create_session()
    connected = await queue.get()

    assert initial.type == "snapshot"
    assert initial.snapshot is None
    assert connected.type == "session.connected"
    assert connected.id > initial.id
    assert connected.snapshot.transcript_entries[0].text == GREETING


@pytest.mark.asyncio
async def test_non_actionable_emergency_does_not_freeze_first_query():
    manager = VoiceSessionManager(retriever=_strong_retriever)
    created = await manager.create_session()
    response = await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="Hello",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
        ),
    )
    snapshot = await manager.get_snapshot(created.session_id)

    assert response.retrieval_started is False
    assert snapshot.retrieval_attempts == 0
    assert snapshot.retrieval_status == RetrievalStatus.IDLE
