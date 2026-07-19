from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from typing import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, WebSocket, status
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from auth.dependencies import DispatcherPrincipal, require_dispatcher
from conversation import (
    ConversationCapacityError,
    ConversationNotFoundError,
    ConversationRegistry,
    HybridRetrievalService,
    Language,
)
from location.agent import LocationCandidate, LocationResolutionError
from observability import log_event
from persistence import (
    ArchiveConflictError,
    ArchivePersistenceUnavailableError,
    ConflictError,
    Incident,
    IncidentArchiveInput,
    IncidentArchiveRepository,
    IncidentEvent,
    IncidentRepository,
    IncidentStatus,
    InMemoryIncidentRepository,
    NotFoundError,
    PsycopgIncidentArchiveRepository,
)
from voice.agent_gateway import AgentVoiceGateway
from voice.config import VoiceRuntimeConfig, frontend_origins
from voice.models import (
    ArchiveIncidentResponse,
    AudioTicketResponse,
    CallerSessionStatus,
    DispatcherIncidentDetail,
    DispatcherLocationCandidate,
    DispatcherLocationSearchResponse,
    DispatcherLocationSelectRequest,
    DispatcherLocationSelectResponse,
    IncidentSummary,
    PublicCreateSessionRequest,
    PublicCreateSessionResponse,
    StopAgentResponse,
    VoiceReadinessResponse,
)


CALL_SCOPE = "call"
AUDIO_SCOPE = "audio"
router = APIRouter()
_call_bearer = HTTPBearer(auto_error=False)


def _build_repository() -> IncidentRepository:
    return InMemoryIncidentRepository()


runtime_config = VoiceRuntimeConfig.from_env()
repository = _build_repository()
archive_repository: IncidentArchiveRepository | None = (
    PsycopgIncidentArchiveRepository(runtime_config.archive_database_url)
    if runtime_config.archive_database_url
    else None
)
registry = ConversationRegistry(
    repository,
    HybridRetrievalService(),
    max_active=runtime_config.max_active_calls,
    connection_deadline_seconds=runtime_config.connection_deadline_seconds,
)
agent_voice_gateway = AgentVoiceGateway(registry)


def get_runtime_config() -> VoiceRuntimeConfig:
    return runtime_config


def get_repository() -> IncidentRepository:
    return repository


def get_archive_repository() -> IncidentArchiveRepository | None:
    return archive_repository


def get_registry() -> ConversationRegistry:
    return registry


def get_voice_gateway() -> AgentVoiceGateway:
    return agent_voice_gateway


def _caller_status(incident: Incident) -> CallerSessionStatus:
    return CallerSessionStatus(
        session_id=incident.id,
        status=incident.status.value,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
        expires_at=incident.expires_at,
    )


def _incident_summary(incident: Incident) -> IncidentSummary:
    return IncidentSummary(
        id=incident.id,
        status=incident.status.value,
        sop_id=incident.sop_id,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
        expires_at=incident.expires_at,
    )


async def require_call_credential(
    incident_id: UUID,
    credentials: HTTPAuthorizationCredentials | None = Depends(_call_bearer),
    repo: IncidentRepository = Depends(get_repository),
):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Call bearer token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    grant = await repo.validate_credential(
        credentials.credentials,
        incident_id=incident_id,
        scope=CALL_SCOPE,
    )
    if grant is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid call bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return grant


@router.post(
    "/voice/sessions",
    response_model=PublicCreateSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_voice_session(
    request: PublicCreateSessionRequest,
    conversation_registry: ConversationRegistry = Depends(get_registry),
    repo: IncidentRepository = Depends(get_repository),
    config: VoiceRuntimeConfig = Depends(get_runtime_config),
):
    try:
        orchestrator = await conversation_registry.create(
            language=Language(request.language),
            consent_version=request.consent.version,
            consent_accepted_at=datetime.now(UTC),
        )
    except ConversationCapacityError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum active call capacity reached.",
        ) from exc

    try:
        issued = await repo.create_credential(
            orchestrator.incident_id,
            scope=CALL_SCOPE,
            ttl=timedelta(seconds=config.call_credential_seconds),
        )
        incident = await repo.get_incident(orchestrator.incident_id)
    except Exception:
        await conversation_registry.remove(orchestrator.incident_id)
        raise
    return PublicCreateSessionResponse(
        incident_id=incident.id,
        session_id=incident.id,
        call_token=issued.token,
        expires_at=issued.grant.expires_at,
        status=incident.status.value,
    )


@router.get("/voice/sessions/{incident_id}", response_model=CallerSessionStatus)
async def read_voice_session_status(
    incident_id: UUID,
    _=Depends(require_call_credential),
    repo: IncidentRepository = Depends(get_repository),
):
    try:
        return _caller_status(await repo.get_incident(incident_id))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Incident not found.") from exc


@router.post("/voice/sessions/{incident_id}/end", response_model=CallerSessionStatus)
async def end_voice_session(
    incident_id: UUID,
    _=Depends(require_call_credential),
    conversation_registry: ConversationRegistry = Depends(get_registry),
    repo: IncidentRepository = Depends(get_repository),
):
    try:
        orchestrator = await conversation_registry.get(incident_id)
        await orchestrator.caller_end()
        incident = await repo.get_incident(incident_id)
    except ConversationNotFoundError as exc:
        try:
            incident = await repo.get_incident(incident_id)
        except NotFoundError as not_found:
            raise HTTPException(status_code=404, detail="Incident not found.") from not_found
        if incident.status is IncidentStatus.ACTIVE:
            raise HTTPException(status_code=409, detail="Call runtime is unavailable.") from exc
    return _caller_status(incident)


@router.post(
    "/voice/sessions/{incident_id}/socket-ticket",
    response_model=AudioTicketResponse,
)
async def create_socket_ticket(
    incident_id: UUID,
    _=Depends(require_call_credential),
    repo: IncidentRepository = Depends(get_repository),
    config: VoiceRuntimeConfig = Depends(get_runtime_config),
):
    issued = await repo.create_credential(
        incident_id,
        scope=AUDIO_SCOPE,
        ttl=timedelta(seconds=config.audio_ticket_seconds),
    )
    return AudioTicketResponse(ticket=issued.token, expires_at=issued.grant.expires_at)


@router.websocket("/voice/sessions/{incident_id}/audio")
async def voice_audio_stream(
    websocket: WebSocket,
    incident_id: UUID,
    repo: IncidentRepository = Depends(get_repository),
    conversation_registry: ConversationRegistry = Depends(get_registry),
    gateway: AgentVoiceGateway = Depends(get_voice_gateway),
):
    if websocket.headers.get("origin") not in frontend_origins():
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    try:
        await conversation_registry.get(incident_id)
    except ConversationNotFoundError:
        await websocket.close(code=1008, reason="Conversation is not active")
        return
    ticket = websocket.query_params.get("ticket")
    grant = None
    if ticket:
        grant = await repo.consume_credential(
            ticket,
            incident_id=incident_id,
            scope=AUDIO_SCOPE,
        )
    if grant is None:
        await websocket.close(code=1008, reason="Invalid or expired audio ticket")
        return
    await gateway.handle(websocket, incident_id)


@router.get(
    "/voice/readiness",
    response_model=VoiceReadinessResponse,
    responses={503: {"model": VoiceReadinessResponse}},
)
async def voice_readiness(
    gateway: AgentVoiceGateway = Depends(get_voice_gateway),
    repo: IncidentRepository = Depends(get_repository),
):
    readiness = gateway.readiness()
    try:
        await asyncio.wait_for(repo.list_recent(limit=1), timeout=6)
    except Exception as exc:
        log_event("voice_readiness_persistence_failed", error_type=type(exc).__name__)
        readiness = readiness.model_copy(
            update={
                "ready": False,
                "persistence_ready": False,
                "issues": ["persistence_unavailable"],
            }
        )
    if not readiness.ready:
        return JSONResponse(status_code=503, content=readiness.model_dump(mode="json"))
    return readiness


@router.get("/dispatch/incidents", response_model=list[IncidentSummary])
async def list_dispatch_incidents(
    limit: int = Query(100, ge=1, le=100),
    _: DispatcherPrincipal = Depends(require_dispatcher),
    repo: IncidentRepository = Depends(get_repository),
):
    return [_incident_summary(row) for row in await repo.list_recent(limit=limit)]


@router.get("/dispatch/incidents/{incident_id}", response_model=DispatcherIncidentDetail)
async def read_dispatch_incident(
    incident_id: UUID,
    _: DispatcherPrincipal = Depends(require_dispatcher),
    repo: IncidentRepository = Depends(get_repository),
):
    try:
        incident = await repo.get_incident(incident_id)
        turns, actions, retrievals = await asyncio.gather(
            repo.list_final_turns(incident_id),
            repo.list_actions(incident_id),
            repo.list_retrieval_attempts(incident_id),
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Incident not found.") from exc
    return {
        "incident": {
            **_incident_summary(incident).model_dump(),
            "version": incident.version,
            "language": incident.language,
            "consent_version": incident.consent_version,
            "consent_accepted_at": incident.consent_accepted_at,
            "closure_reason": incident.closure_reason,
            "caller_reported_name": incident.caller_reported_name,
            "caller_reported_location": incident.caller_reported_location,
            "caller_reported_callback": incident.caller_reported_callback,
            "latitude": incident.latitude,
            "longitude": incident.longitude,
            "geocoded_address": incident.geocoded_address,
            "normalized_location": incident.normalized_location,
            "location_status": incident.location_status,
            "location_source": incident.location_source,
        },
        "final_turns": turns,
        "actions": actions,
        "retrieval_attempts": retrievals,
    }


def _dispatcher_location_candidate(
    candidate: LocationCandidate,
) -> DispatcherLocationCandidate:
    return DispatcherLocationCandidate(
        mapbox_id=candidate.mapbox_id,
        name=candidate.name,
        full_address=candidate.full_address,
        feature_type=candidate.feature_type,
        latitude=candidate.latitude,
        longitude=candidate.longitude,
        score=candidate.score,
    )


@router.get(
    "/dispatch/incidents/{incident_id}/locations/search",
    response_model=DispatcherLocationSearchResponse,
)
async def search_dispatch_location(
    incident_id: UUID,
    q: str = Query(..., min_length=2, max_length=256),
    _: DispatcherPrincipal = Depends(require_dispatcher),
    conversation_registry: ConversationRegistry = Depends(get_registry),
    repo: IncidentRepository = Depends(get_repository),
):
    try:
        incident = await repo.get_incident(incident_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Incident not found.") from exc
    if incident.status is not IncidentStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="Incident is no longer active.")
    location_agent = conversation_registry.location_agent
    if location_agent is None:
        raise HTTPException(status_code=503, detail="Location search is unavailable.")
    try:
        candidates = await location_agent.search_candidates(q)
    except LocationResolutionError as exc:
        raise HTTPException(status_code=503, detail="Location search is unavailable.") from exc
    return DispatcherLocationSearchResponse(
        query=q,
        candidates=[_dispatcher_location_candidate(item) for item in candidates],
    )


@router.post(
    "/dispatch/incidents/{incident_id}/locations/select",
    response_model=DispatcherLocationSelectResponse,
)
async def select_dispatch_location(
    incident_id: UUID,
    payload: DispatcherLocationSelectRequest,
    principal: DispatcherPrincipal = Depends(require_dispatcher),
    conversation_registry: ConversationRegistry = Depends(get_registry),
    repo: IncidentRepository = Depends(get_repository),
):
    try:
        incident = await repo.get_incident(incident_id)
        orchestrator = await conversation_registry.get(incident_id)
    except (NotFoundError, ConversationNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Active incident not found.") from exc
    if incident.status is not IncidentStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="Incident is no longer active.")
    location_agent = conversation_registry.location_agent
    if location_agent is None:
        raise HTTPException(status_code=503, detail="Location search is unavailable.")
    action_key = f"dispatcher:location:{payload.idempotency_key}"
    await repo.reserve_action(
        incident_id,
        idempotency_key=action_key,
        action_type="confirm_location",
        details={
            "query": payload.query,
            "mapbox_id": payload.mapbox_id,
            "dispatcher_subject": principal.subject,
        },
    )
    try:
        candidates = await location_agent.search_candidates(payload.query)
        candidate = next(
            (item for item in candidates if item.mapbox_id == payload.mapbox_id), None
        )
        if candidate is None:
            raise HTTPException(status_code=409, detail="Location candidate is no longer valid.")
        await orchestrator.dispatcher_confirm_location(candidate, payload.query)
        await repo.complete_action(
            incident_id,
            idempotency_key=action_key,
            result={
                "mapbox_id": candidate.mapbox_id,
                "full_address": candidate.full_address,
            },
        )
    except HTTPException:
        await repo.fail_action(
            incident_id,
            idempotency_key=action_key,
            result={"reason": "candidate_invalid"},
        )
        raise
    except LocationResolutionError as exc:
        await repo.fail_action(
            incident_id,
            idempotency_key=action_key,
            result={"reason": "provider_unavailable"},
        )
        raise HTTPException(status_code=503, detail="Location search is unavailable.") from exc
    return DispatcherLocationSelectResponse(
        incident_id=incident_id,
        candidate=_dispatcher_location_candidate(candidate),
    )


@router.post(
    "/dispatch/incidents/{incident_id}/stop-agent",
    response_model=StopAgentResponse,
)
async def stop_dispatch_agent(
    incident_id: UUID,
    principal: DispatcherPrincipal = Depends(require_dispatcher),
    conversation_registry: ConversationRegistry = Depends(get_registry),
    repo: IncidentRepository = Depends(get_repository),
):
    try:
        incident = await repo.get_incident(incident_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Incident not found.") from exc
    action_key = "dispatcher:stop-agent"
    if incident.status is IncidentStatus.ACTIVE:
        await repo.reserve_action(
            incident_id,
            idempotency_key=action_key,
            action_type="stop_agent",
            details={"principal_subject": principal.subject},
        )
        try:
            orchestrator = await conversation_registry.get(incident_id)
            await orchestrator.dispatcher_kill()
        except (ConversationNotFoundError, ConflictError):
            pass

        for _ in range(8):
            incident = await repo.get_incident(incident_id)
            if incident.status is not IncidentStatus.ACTIVE:
                break
            try:
                incident = await repo.kill_incident(
                    incident_id,
                    expected_version=incident.version,
                    closure_reason="dispatcher_killed",
                )
                break
            except ConflictError:
                continue
        incident = await repo.get_incident(incident_id)
        result = {"stopped": incident.status is IncidentStatus.KILLED, "status": incident.status.value}
        if incident.status is IncidentStatus.KILLED:
            await repo.complete_action(
                incident_id,
                idempotency_key=action_key,
                result=result,
                allow_terminal=True,
            )
        else:
            await repo.fail_action(
                incident_id,
                idempotency_key=action_key,
                result=result,
                allow_terminal=True,
            )
    return StopAgentResponse(
        incident_id=incident.id,
        status=incident.status.value,
        stopped=incident.status is IncidentStatus.KILLED,
    )


@router.post(
    "/dispatch/incidents/{incident_id}/archive",
    response_model=ArchiveIncidentResponse,
)
async def archive_dispatch_incident(
    incident_id: UUID,
    principal: DispatcherPrincipal = Depends(require_dispatcher),
    repo: IncidentRepository = Depends(get_repository),
    archive_repo: IncidentArchiveRepository | None = Depends(get_archive_repository),
):
    try:
        incident = await repo.get_incident(incident_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Incident not found.") from exc
    if incident.status is IncidentStatus.ACTIVE:
        raise HTTPException(
            status_code=409, detail="Only terminal incidents can be archived."
        )
    if datetime.now(UTC) >= incident.expires_at:
        raise HTTPException(status_code=410, detail="Incident retention has expired.")
    if archive_repo is None:
        raise HTTPException(
            status_code=503, detail="Incident archive storage is not configured."
        )
    assert incident.closure_reason is not None
    record = IncidentArchiveInput(
        incident_id=incident.id,
        caller_reported_name=incident.caller_reported_name,
        caller_reported_location=incident.caller_reported_location,
        caller_reported_callback=incident.caller_reported_callback,
        latitude=incident.latitude,
        longitude=incident.longitude,
        geocoded_address=incident.geocoded_address,
        normalized_location=incident.normalized_location,
        location_status=incident.location_status,
        location_source=incident.location_source,
        sop_id=incident.sop_id,
        language=incident.language,
        status=incident.status,
        closure_reason=incident.closure_reason,
        incident_created_at=incident.created_at,
        incident_updated_at=incident.updated_at,
        expires_at=incident.expires_at,
        dispatcher_subject=principal.subject,
    )
    try:
        result = await archive_repo.archive(record)
    except ArchiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ArchivePersistenceUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail="Incident archive storage is unavailable."
        ) from exc
    return ArchiveIncidentResponse(
        incident_id=result.archive.incident_id,
        status=result.archive.status.value,
        created=result.created,
        archived_at=result.archive.archived_at,
        expires_at=result.archive.expires_at,
        dispatcher_subject=result.archive.dispatcher_subject,
    )


def _format_sse(event: IncidentEvent) -> str:
    payload = json.dumps(
        {
            "id": event.id,
            "incident_id": str(event.incident_id),
            "type": event.event_type,
            "timestamp": event.created_at.isoformat(),
            "data": event.data,
        },
        separators=(",", ":"),
    )
    return f"id: {event.id}\nevent: {event.event_type}\ndata: {payload}\n\n"


def _event_cursor(cursor: int | None, last_event_id: str | None) -> int:
    if cursor is not None:
        return cursor
    if last_event_id is None or not last_event_id.strip():
        return 0
    try:
        value = int(last_event_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Last-Event-ID must be an integer.") from exc
    if value < 0:
        raise HTTPException(status_code=400, detail="Last-Event-ID must not be negative.")
    return value


@router.get("/dispatch/events")
async def dispatch_events(
    request: Request,
    cursor: int | None = Query(None, ge=0),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    principal: DispatcherPrincipal = Depends(require_dispatcher),
    repo: IncidentRepository = Depends(get_repository),
):
    start_cursor = _event_cursor(cursor, last_event_id)
    try:
        initial_events = await asyncio.wait_for(
            repo.list_global_events(after_id=start_cursor, limit=100), timeout=6
        )
    except Exception as exc:
        log_event("dispatch_event_stream_unavailable", error_type=type(exc).__name__)
        raise HTTPException(
            status_code=503, detail="Incident persistence is unavailable."
        ) from exc

    async def stream() -> AsyncIterator[str]:
        current = start_cursor
        pending_events = initial_events
        heartbeat_at = time.monotonic() + 15
        lifetime = max(
            0.0, (principal.expires_at - datetime.now(UTC)).total_seconds() - 0.1
        )
        expires_at = time.monotonic() + lifetime
        while time.monotonic() < expires_at and not await request.is_disconnected():
            remaining = expires_at - time.monotonic()
            if remaining <= 0:
                return
            try:
                if pending_events is not None:
                    events = pending_events
                    pending_events = None
                else:
                    events = await asyncio.wait_for(
                        repo.list_global_events(after_id=current, limit=100),
                        timeout=remaining,
                    )
            except asyncio.TimeoutError:
                return
            except Exception as exc:
                log_event("dispatch_event_stream_failed", error_type=type(exc).__name__)
                return
            if events:
                for event in events:
                    if time.monotonic() >= expires_at:
                        return
                    current = event.id
                    yield _format_sse(event)
                heartbeat_at = time.monotonic() + 15
                continue
            if time.monotonic() >= heartbeat_at:
                yield "event: heartbeat\ndata: {}\n\n"
                heartbeat_at = time.monotonic() + 15
            await asyncio.sleep(min(0.5, max(0, expires_at - time.monotonic())))

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def run_retention_loop(
    repo: IncidentRepository = repository,
    interval_seconds: int = runtime_config.retention_poll_seconds,
) -> None:
    while True:
        try:
            await repo.purge_expired()
        except Exception as exc:
            log_event("incident_retention_failed", error_type=type(exc).__name__)
        await asyncio.sleep(interval_seconds)
