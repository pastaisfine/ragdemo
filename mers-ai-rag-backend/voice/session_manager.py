import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from hybrid_retriever import (
    classify_hybrid_confidence,
    lexical_retrieve,
    retrieve_sop_bundle_hybrid,
    transcript_has_actionable_context,
)
from skill_cards import normalize_retrieval_query
from voice.models import (
    CreateSessionResponse,
    DashboardEvent,
    LockedSOP,
    RetrievalStatus,
    SessionSnapshot,
    SessionStatus,
    TranscriptAcceptedResponse,
    TranscriptEntry,
    TranscriptPurpose,
    TranscriptRequest,
)


GREETING = "MERS 999. What is your emergency?"
Retriever = Callable[[str, str | None], tuple[dict[str, Any], dict[str, Any]]]


class SessionConflictError(RuntimeError):
    pass


class SessionNotFoundError(LookupError):
    pass


class InvalidSessionStateError(RuntimeError):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def retrieve_for_session(
    query: str, request_id: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    bundle = retrieve_sop_bundle_hybrid(query, k=5, request_id=request_id)
    return bundle, classify_hybrid_confidence(bundle, query)


@dataclass
class _SessionState:
    session_id: str
    status: SessionStatus
    created_at: datetime
    last_activity_at: datetime
    ended_at: datetime | None = None
    transcript_entries: list[TranscriptEntry] = field(default_factory=list)
    partial_transcript: TranscriptEntry | None = None
    final_turn_ids: set[str] = field(default_factory=set)
    first_query: str | None = None
    retry_query: str | None = None
    retrieval_attempts: int = 0
    retrieval_status: RetrievalStatus = RetrievalStatus.IDLE
    retrieval_confidence: str | None = None
    retrieval_reason: str | None = None
    retrieval_closed: bool = False
    locked_sop: LockedSOP | None = None
    locked_sop_content: str | None = None
    error: str | None = None
    retrieval_task: asyncio.Task | None = None

    def snapshot(self) -> SessionSnapshot:
        return SessionSnapshot(
            session_id=self.session_id,
            status=self.status,
            created_at=self.created_at,
            last_activity_at=self.last_activity_at,
            ended_at=self.ended_at,
            transcript_entries=list(self.transcript_entries),
            partial_transcript=self.partial_transcript,
            retrieval_attempts=self.retrieval_attempts,
            retrieval_status=self.retrieval_status,
            retrieval_confidence=self.retrieval_confidence,
            retrieval_reason=self.retrieval_reason,
            locked_sop=self.locked_sop,
            error=self.error,
        )


class VoiceSessionManager:
    def __init__(
        self,
        retriever: Retriever = retrieve_for_session,
        retrieval_timeout_seconds: float = 10,
        idle_timeout: timedelta = timedelta(minutes=30),
        event_queue_size: int = 100,
    ) -> None:
        self._retriever = retriever
        self._retrieval_timeout_seconds = retrieval_timeout_seconds
        self._idle_timeout = idle_timeout
        self._event_queue_size = event_queue_size
        self._session: _SessionState | None = None
        self._subscribers: set[asyncio.Queue[DashboardEvent]] = set()
        self._event_id = 0
        self._lock = asyncio.Lock()
        self._cleanup_task: asyncio.Task | None = None

    async def start(self) -> None:
        if not self._cleanup_task or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def stop(self) -> None:
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None
        async with self._lock:
            if self._session and self._session.retrieval_task:
                self._session.retrieval_task.cancel()

    async def create_session(self) -> CreateSessionResponse:
        async with self._lock:
            if self._session and self._session.status == SessionStatus.CONNECTED:
                raise SessionConflictError("A voice session is already active.")

            now = utc_now()
            session_id = str(uuid4())
            greeting = TranscriptEntry(
                turn_id=f"{session_id}:greeting",
                role="agent",
                text=GREETING,
                final=True,
                timestamp=now,
            )
            self._session = _SessionState(
                session_id=session_id,
                status=SessionStatus.CONNECTED,
                created_at=now,
                last_activity_at=now,
                transcript_entries=[greeting],
                final_turn_ids={greeting.turn_id},
            )
            self._publish_locked("session.connected")
            return CreateSessionResponse(
                session_id=session_id,
                status=SessionStatus.CONNECTED,
                greeting=GREETING,
            )

    async def get_snapshot(self, session_id: str | None = None) -> SessionSnapshot | None:
        async with self._lock:
            if not self._session:
                return None
            if session_id and self._session.session_id != session_id:
                raise SessionNotFoundError("Voice session not found.")
            return self._session.snapshot()

    async def submit_transcript(
        self, session_id: str, request: TranscriptRequest
    ) -> TranscriptAcceptedResponse:
        retrieval_started = False
        async with self._lock:
            session = self._require_connected_session(session_id)
            now = utc_now()
            turn_id = request.turn_id or f"caller:{uuid4()}"
            session.last_activity_at = now

            if not request.final:
                if turn_id in session.final_turn_ids:
                    return TranscriptAcceptedResponse(
                        duplicate=True,
                        turn_id=turn_id,
                        retrieval_status=session.retrieval_status,
                    )
                session.partial_transcript = TranscriptEntry(
                    turn_id=turn_id,
                    role="caller",
                    text=request.text,
                    final=False,
                    timestamp=now,
                )
                self._publish_locked("transcript.partial")
                return TranscriptAcceptedResponse(
                    turn_id=turn_id,
                    retrieval_status=session.retrieval_status,
                )

            if turn_id in session.final_turn_ids:
                return TranscriptAcceptedResponse(
                    duplicate=True,
                    turn_id=turn_id,
                    retrieval_status=session.retrieval_status,
                )

            session.final_turn_ids.add(turn_id)
            session.partial_transcript = None
            session.transcript_entries.append(
                TranscriptEntry(
                    turn_id=turn_id,
                    role="caller",
                    text=request.text,
                    final=True,
                    timestamp=now,
                )
            )
            self._publish_locked("transcript.final")

            if self._can_start_initial_retrieval(session, request):
                session.first_query = request.text
                self._start_retrieval_locked(session, request.text)
                retrieval_started = True
            elif self._can_start_retry(session, request):
                session.retry_query = request.text
                self._start_retrieval_locked(session, request.text)
                retrieval_started = True

            return TranscriptAcceptedResponse(
                turn_id=turn_id,
                retrieval_started=retrieval_started,
                retrieval_status=session.retrieval_status,
            )

    async def end_session(self, session_id: str) -> SessionSnapshot:
        async with self._lock:
            session = self._require_connected_session(session_id)
            now = utc_now()
            session.status = SessionStatus.ENDED
            session.ended_at = now
            session.last_activity_at = now
            session.partial_transcript = None
            session.retrieval_closed = True
            if session.retrieval_task:
                session.retrieval_task.cancel()
                session.retrieval_task = None
                session.retrieval_status = RetrievalStatus.FAILED
                session.error = "Session ended before SOP retrieval completed."
            self._publish_locked("session.ended")
            return session.snapshot()

    async def subscribe(self) -> asyncio.Queue[DashboardEvent]:
        async with self._lock:
            queue: asyncio.Queue[DashboardEvent] = asyncio.Queue(
                maxsize=self._event_queue_size
            )
            self._subscribers.add(queue)
            queue.put_nowait(self._build_event_locked("snapshot", increment=False))
            return queue

    async def unsubscribe(self, queue: asyncio.Queue[DashboardEvent]) -> None:
        async with self._lock:
            self._subscribers.discard(queue)

    async def wait_for_retrieval(self, session_id: str) -> None:
        async with self._lock:
            session = self._require_session(session_id)
            task = session.retrieval_task
        if task:
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def expire_idle(self, now: datetime | None = None) -> bool:
        now = now or utc_now()
        async with self._lock:
            session = self._session
            if not session or session.status != SessionStatus.CONNECTED:
                return False
            if now - session.last_activity_at < self._idle_timeout:
                return False

            session.status = SessionStatus.EXPIRED
            session.ended_at = now
            session.last_activity_at = now
            session.partial_transcript = None
            session.retrieval_closed = True
            if session.retrieval_task:
                session.retrieval_task.cancel()
                session.retrieval_task = None
                session.retrieval_status = RetrievalStatus.FAILED
                session.error = "Session expired before SOP retrieval completed."
            self._publish_locked("session.expired")
            return True

    def _can_start_initial_retrieval(
        self, session: _SessionState, request: TranscriptRequest
    ) -> bool:
        if (
            request.purpose != TranscriptPurpose.EMERGENCY
            or session.first_query is not None
            or session.retrieval_attempts != 0
            or session.retrieval_closed
        ):
            return False
        normalized = normalize_retrieval_query(request.text)
        lexical_matches = lexical_retrieve(normalized)
        return transcript_has_actionable_context(request.text, lexical_matches)

    @staticmethod
    def _can_start_retry(
        session: _SessionState, request: TranscriptRequest
    ) -> bool:
        return (
            request.purpose == TranscriptPurpose.EMERGENCY_CLARIFICATION
            and session.retrieval_attempts == 1
            and session.retrieval_status == RetrievalStatus.WEAK
            and not session.retrieval_closed
            and session.locked_sop is None
        )

    def _start_retrieval_locked(self, session: _SessionState, query: str) -> None:
        session.retrieval_attempts += 1
        attempt = session.retrieval_attempts
        session.retrieval_status = RetrievalStatus.RETRIEVING
        session.retrieval_confidence = None
        session.retrieval_reason = None
        session.error = None
        self._publish_locked("retrieval.started")
        session.retrieval_task = asyncio.create_task(
            self._run_retrieval(session.session_id, attempt, query)
        )

    async def _run_retrieval(
        self, session_id: str, attempt: int, query: str
    ) -> None:
        try:
            bundle, confidence = await asyncio.wait_for(
                asyncio.to_thread(
                    self._retriever, query, f"{session_id}:attempt-{attempt}"
                ),
                timeout=self._retrieval_timeout_seconds,
            )
        except asyncio.TimeoutError:
            await self._apply_retrieval_failure(
                session_id,
                attempt,
                RetrievalStatus.TIMED_OUT,
                "SOP retrieval timed out.",
            )
            return
        except asyncio.CancelledError:
            return
        except Exception as exc:
            await self._apply_retrieval_failure(
                session_id,
                attempt,
                RetrievalStatus.FAILED,
                f"SOP retrieval failed: {type(exc).__name__}.",
            )
            return

        async with self._lock:
            session = self._session
            if not self._result_still_applies(session, session_id, attempt):
                return

            session.retrieval_confidence = confidence.get("confidence")
            session.retrieval_reason = confidence.get("reason")
            best_match = bundle.get("best_match")
            if (
                confidence.get("should_generate")
                and best_match
                and bundle.get("full_sop")
            ):
                session.retrieval_status = RetrievalStatus.LOCKED
                session.retrieval_closed = True
                session.locked_sop = LockedSOP(
                    sop_id=best_match["sop_id"],
                    skill_name=best_match.get("skill_name"),
                    emergency_type=best_match.get("emergency_type"),
                    priority_level=best_match.get("priority_level"),
                    full_sop_ref=best_match.get("full_sop_ref"),
                )
                session.locked_sop_content = bundle["full_sop"]
                session.retrieval_task = None
                self._publish_locked("retrieval.locked")
                return

            session.retrieval_status = RetrievalStatus.WEAK
            session.retrieval_closed = attempt >= 2
            session.locked_sop = None
            session.locked_sop_content = None
            session.retrieval_task = None
            self._publish_locked("retrieval.weak")

    async def _apply_retrieval_failure(
        self,
        session_id: str,
        attempt: int,
        status: RetrievalStatus,
        error: str,
    ) -> None:
        async with self._lock:
            session = self._session
            if not self._result_still_applies(session, session_id, attempt):
                return
            session.retrieval_status = status
            session.retrieval_closed = True
            session.error = error
            session.locked_sop = None
            session.locked_sop_content = None
            session.retrieval_task = None
            self._publish_locked("retrieval.failed")

    @staticmethod
    def _result_still_applies(
        session: _SessionState | None, session_id: str, attempt: int
    ) -> bool:
        return bool(
            session
            and session.session_id == session_id
            and session.status == SessionStatus.CONNECTED
            and session.retrieval_attempts == attempt
        )

    def _require_session(self, session_id: str) -> _SessionState:
        if not self._session or self._session.session_id != session_id:
            raise SessionNotFoundError("Voice session not found.")
        return self._session

    def _require_connected_session(self, session_id: str) -> _SessionState:
        session = self._require_session(session_id)
        if session.status != SessionStatus.CONNECTED:
            raise InvalidSessionStateError("Voice session is not active.")
        return session

    def _publish_locked(self, event_type: str) -> None:
        event = self._build_event_locked(event_type, increment=True)
        for queue in tuple(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(event)

    def _build_event_locked(
        self, event_type: str, increment: bool
    ) -> DashboardEvent:
        if increment:
            self._event_id += 1
        return DashboardEvent(
            id=self._event_id,
            type=event_type,
            session_id=self._session.session_id if self._session else None,
            timestamp=utc_now(),
            snapshot=self._session.snapshot() if self._session else None,
        )

    async def _cleanup_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(60)
                await self.expire_idle()
        except asyncio.CancelledError:
            return
