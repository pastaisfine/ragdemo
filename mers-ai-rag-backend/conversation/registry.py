import asyncio
import os
from datetime import datetime
from typing import Callable
from uuid import UUID

from conversation.intake_extraction import (
    GeminiIntakeExtractionService,
    IntakeExtractionService,
)
from conversation.models import Language
from conversation.orchestrator import ConversationOrchestrator
from conversation.retrieval import RetrievalService
from conversation.wording import WordingService
from location.agent import GeminiLocationCorrector, LocationAgent
from persistence.repository import IncidentRepository


class ConversationCapacityError(RuntimeError):
    pass


class ConversationNotFoundError(LookupError):
    pass


OrchestratorFactory = Callable[..., ConversationOrchestrator]


class ConversationRegistry:
    """Incident-scoped orchestrator registry capped at five active calls."""

    def __init__(
        self,
        repository: IncidentRepository,
        retrieval_service: RetrievalService,
        *,
        intake_extraction_service: IntakeExtractionService | None = None,
        wording_service: WordingService | None = None,
        max_active: int = 5,
        retrieval_timeout_seconds: float = 10.0,
        connection_deadline_seconds: float = 30.0,
        orchestrator_factory: OrchestratorFactory = ConversationOrchestrator,
        location_agent: LocationAgent | None = None,
    ) -> None:
        if not 1 <= max_active <= 5:
            raise ValueError("max_active must be between 1 and 5")
        if connection_deadline_seconds <= 0:
            raise ValueError("connection_deadline_seconds must be positive")
        self._repository = repository
        self._retrieval_service = retrieval_service
        self._intake_extraction_service = (
            intake_extraction_service or GeminiIntakeExtractionService()
        )
        self._wording_service = wording_service
        self._max_active = max_active
        self._retrieval_timeout = retrieval_timeout_seconds
        self._connection_deadline = connection_deadline_seconds
        self._factory = orchestrator_factory
        if location_agent is None and os.getenv("MAPBOX_API_KEY"):
            corrector = (
                GeminiLocationCorrector() if GeminiLocationCorrector.available() else None
            )
            location_agent = LocationAgent(corrector=corrector)
        self._location_agent = location_agent
        self._orchestrators: dict[UUID, ConversationOrchestrator] = {}
        self._connection_deadlines: dict[UUID, asyncio.Task[None]] = {}
        self._cleanup_tasks: set[asyncio.Task[None]] = set()
        self._lock = asyncio.Lock()

    @property
    def max_active(self) -> int:
        return self._max_active

    @property
    def location_agent(self) -> LocationAgent | None:
        return self._location_agent

    async def create(
        self,
        *,
        consent_version: str,
        consent_accepted_at: datetime,
        incident_id: UUID | None = None,
        language: Language = Language.ENGLISH,
    ) -> ConversationOrchestrator:
        async with self._lock:
            if len(self._orchestrators) >= self._max_active:
                raise ConversationCapacityError(
                    f"active conversation limit of {self._max_active} reached"
                )
            incident = await self._repository.create_incident(
                language=language.value,
                consent_version=consent_version,
                consent_accepted_at=consent_accepted_at,
                incident_id=incident_id,
            )
            orchestrator = self._build(incident.id, language)
            self._orchestrators[incident.id] = orchestrator
            try:
                await orchestrator.start()
            except Exception:
                self._orchestrators.pop(incident.id, None)
                raise
            self._schedule_connection_deadline(incident.id, orchestrator)
            return orchestrator

    async def add_existing(
        self,
        incident_id: UUID,
        *,
        language: Language = Language.ENGLISH,
    ) -> ConversationOrchestrator:
        async with self._lock:
            existing = self._orchestrators.get(incident_id)
            if existing is not None:
                return existing
            if len(self._orchestrators) >= self._max_active:
                raise ConversationCapacityError(
                    f"active conversation limit of {self._max_active} reached"
                )
            orchestrator = self._build(incident_id, language)
            self._orchestrators[incident_id] = orchestrator
            try:
                await orchestrator.start()
            except Exception:
                self._orchestrators.pop(incident_id, None)
                raise
            self._schedule_connection_deadline(incident_id, orchestrator)
            return orchestrator

    async def get(self, incident_id: UUID) -> ConversationOrchestrator:
        async with self._lock:
            try:
                return self._orchestrators[incident_id]
            except KeyError as exc:
                raise ConversationNotFoundError(
                    f"conversation for incident {incident_id} was not found"
                ) from exc

    async def mark_connected(self, incident_id: UUID) -> ConversationOrchestrator:
        """Claim an active orchestrator and cancel its pre-connection deadline."""
        async with self._lock:
            try:
                orchestrator = self._orchestrators[incident_id]
            except KeyError as exc:
                raise ConversationNotFoundError(
                    f"conversation for incident {incident_id} was not found"
                ) from exc
            deadline = self._connection_deadlines.pop(incident_id, None)
            if deadline is not None:
                deadline.cancel()
            return orchestrator

    async def remove(self, incident_id: UUID, *, close: bool = True) -> bool:
        async with self._lock:
            orchestrator = self._orchestrators.pop(incident_id, None)
            deadline = self._connection_deadlines.pop(incident_id, None)
        if deadline is not None:
            deadline.cancel()
        if orchestrator is None:
            return False
        if close:
            await orchestrator.close()
        return True

    async def close(self) -> None:
        async with self._lock:
            orchestrators = tuple(self._orchestrators.values())
            self._orchestrators.clear()
            deadlines = tuple(self._connection_deadlines.values())
            self._connection_deadlines.clear()
        for deadline in deadlines:
            deadline.cancel()
        if deadlines:
            await asyncio.gather(*deadlines, return_exceptions=True)
        await asyncio.gather(
            *(orchestrator.close() for orchestrator in orchestrators),
            return_exceptions=False,
        )
        if self._cleanup_tasks:
            await asyncio.gather(*tuple(self._cleanup_tasks))

    async def active_count(self) -> int:
        async with self._lock:
            return len(self._orchestrators)

    def _build(
        self, incident_id: UUID, language: Language
    ) -> ConversationOrchestrator:
        return self._factory(
            incident_id,
            self._repository,
            self._retrieval_service,
            intake_extraction_service=self._intake_extraction_service,
            wording_service=self._wording_service,
            language=language,
            retrieval_timeout_seconds=self._retrieval_timeout,
            location_agent=self._location_agent,
            on_terminal=self._release,
        )

    async def _release(self, incident_id: UUID) -> None:
        async with self._lock:
            orchestrator = self._orchestrators.pop(incident_id, None)
            deadline = self._connection_deadlines.pop(incident_id, None)
        if deadline is not None:
            deadline.cancel()
        if orchestrator is not None:
            task = asyncio.create_task(orchestrator.close())
            self._cleanup_tasks.add(task)
            task.add_done_callback(self._cleanup_tasks.discard)

    def _schedule_connection_deadline(
        self, incident_id: UUID, orchestrator: ConversationOrchestrator
    ) -> None:
        task = asyncio.create_task(
            self._expire_unconnected(incident_id, orchestrator),
            name=f"conversation-connect-deadline:{incident_id}",
        )
        self._connection_deadlines[incident_id] = task
        self._cleanup_tasks.add(task)
        task.add_done_callback(self._cleanup_tasks.discard)

    async def _expire_unconnected(
        self, incident_id: UUID, orchestrator: ConversationOrchestrator
    ) -> None:
        try:
            await asyncio.sleep(self._connection_deadline)
            async with self._lock:
                if self._orchestrators.get(incident_id) is not orchestrator:
                    return
                self._orchestrators.pop(incident_id, None)
                self._connection_deadlines.pop(incident_id, None)
            await orchestrator.close()
        except asyncio.CancelledError:
            return
