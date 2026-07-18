import os

import pytest

from voice.models import RetrievalStatus, TranscriptPurpose, TranscriptRequest
from voice.session_manager import VoiceSessionManager


pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("RUN_LIVE_RAG_TESTS") != "1",
        reason="Set RUN_LIVE_RAG_TESTS=1 to use Gemini and Supabase.",
    ),
]


@pytest.mark.asyncio
async def test_live_session_locks_med_001_and_publishes_event():
    manager = VoiceSessionManager()
    queue = await manager.subscribe()
    await queue.get()
    created = await manager.create_session()
    await queue.get()

    accepted = await manager.submit_transcript(
        created.session_id,
        TranscriptRequest(
            text="My father collapsed and he is not breathing.",
            final=True,
            purpose=TranscriptPurpose.EMERGENCY,
            turn_id="caller-1",
        ),
    )
    await manager.wait_for_retrieval(created.session_id)

    event_types = []
    while not queue.empty():
        event_types.append((await queue.get()).type)
    snapshot = await manager.get_snapshot(created.session_id)

    assert accepted.retrieval_started is True
    assert "retrieval.started" in event_types
    assert "retrieval.locked" in event_types
    assert snapshot.retrieval_status == RetrievalStatus.LOCKED
    assert snapshot.locked_sop.sop_id == "MED-CARDIAC-ARREST-001"
    assert snapshot.retrieval_confidence in {"strong", "acceptable"}
