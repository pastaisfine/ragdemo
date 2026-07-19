import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from auth.dependencies import get_dispatcher_verifier
from auth.verifier import VerifiedJWT
from conversation import ConversationRegistry, RetrievalResult
from main import app
from location.agent import LocationCandidate
from persistence import (
    ArchivePersistenceUnavailableError,
    ArchiveWriteResult,
    ConflictError,
    IncidentArchive,
    InMemoryIncidentRepository,
    PersistenceUnavailableError,
)
from persistence.models import IncidentEvent
from voice.config import VoiceRuntimeConfig
from voice.models import VoiceReadinessResponse
from voice.router import (
    _format_sse,
    get_archive_repository,
    get_registry,
    get_repository,
    get_runtime_config,
    get_voice_gateway,
)


class NoopRetrieval:
    async def retrieve(self, query: str, *, request_id: str) -> RetrievalResult:
        return RetrievalResult(
            query=query,
            strong=False,
            confidence="weak",
            reason="test",
            reason_code="test",
        )


class FakeVerifier:
    def verify(self, token: str) -> VerifiedJWT:
        roles = frozenset({"dispatcher"}) if token == "dispatcher-token" else frozenset()
        return VerifiedJWT(
            subject="test-user",
            roles=roles,
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
            claims={},
        )


class FakeGateway:
    @staticmethod
    def readiness() -> VoiceReadinessResponse:
        return VoiceReadinessResponse(
            ready=True,
            missing=[],
            assemblyai_model="test-stt",
            cartesia_model="test-tts",
        )

    @staticmethod
    async def handle(websocket, incident_id):
        await websocket.accept()
        await websocket.send_json({"type": "test.connected", "incident_id": str(incident_id)})
        await websocket.close()


class StubLocationSearch:
    def __init__(self, candidate: LocationCandidate) -> None:
        self.candidate = candidate
        self.queries = []

    async def search_candidates(self, query: str):
        self.queries.append(query)
        return (self.candidate,)


class UnavailableRepository(InMemoryIncidentRepository):
    async def create_incident(self, **kwargs):
        raise PersistenceUnavailableError("test persistence unavailable")

    async def list_recent(self, *, limit: int = 5):
        raise PersistenceUnavailableError("test persistence unavailable")

    async def list_global_events(self, *, after_id: int = 0, limit: int = 100):
        raise PersistenceUnavailableError("test persistence unavailable")


class FakeArchiveRepository:
    def __init__(self):
        self.inputs = []
        self.rows = {}

    async def archive(self, record):
        self.inputs.append(record)
        existing = self.rows.get(record.incident_id)
        if existing is not None:
            return ArchiveWriteResult(existing, created=False)
        archive = IncidentArchive(
            incident_id=record.incident_id,
            status=record.status,
            archived_at=datetime.now(UTC),
            expires_at=record.expires_at,
            dispatcher_subject=record.dispatcher_subject,
        )
        self.rows[record.incident_id] = archive
        return ArchiveWriteResult(archive, created=True)

    async def purge_expired(self):
        return 0


class UnavailableArchiveRepository(FakeArchiveRepository):
    async def archive(self, record):
        raise ArchivePersistenceUnavailableError("sensitive database error")


@contextmanager
def api_client(
    *,
    max_active: int = 5,
    repository=None,
    archive_repository=None,
    location_agent=None,
):
    repository = repository or InMemoryIncidentRepository()
    archive_repository = archive_repository or FakeArchiveRepository()
    registry = ConversationRegistry(
        repository,
        NoopRetrieval(),
        max_active=max_active,
        location_agent=location_agent,
    )
    config = VoiceRuntimeConfig(max_active_calls=max_active)
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_registry] = lambda: registry
    app.dependency_overrides[get_runtime_config] = lambda: config
    app.dependency_overrides[get_archive_repository] = lambda: archive_repository
    app.dependency_overrides[get_dispatcher_verifier] = FakeVerifier
    try:
        with TestClient(app) as client:
            yield client, repository
    finally:
        app.dependency_overrides.clear()


def create_session(client: TestClient, language: str = "en") -> dict:
    response = client.post(
        "/voice/sessions",
        json={
            "language": language,
            "consent": {"accepted": True, "version": "training-v1"},
        },
    )
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_create_requires_explicit_consent_and_persists_request_metadata():
    with api_client() as (client, repository):
        assert client.post("/voice/sessions").status_code == 422
        rejected = client.post(
            "/voice/sessions",
            json={
                "language": "en",
                "consent": {"accepted": False, "version": "training-v1"},
            },
        )
        assert rejected.status_code == 422

        created = create_session(client, "ms")
        assert created["incident_id"] == created["session_id"]
        assert created["status"] == "active"
        assert set(created) == {
            "incident_id",
            "session_id",
            "call_token",
            "expires_at",
            "status",
        }
        incident = repository._incidents[UUID(created["incident_id"])]
        assert incident.language == "ms"
        assert incident.consent_version == "training-v1"
        assert incident.consent_accepted_at.tzinfo is not None
        assert incident.closure_reason is None
        assert (incident.expires_at - incident.created_at).total_seconds() == 24 * 60 * 60
        client.post(
            f"/voice/sessions/{created['session_id']}/end",
            headers=bearer(created["call_token"]),
        )


def test_capacity_is_enforced_by_phase4_registry():
    with api_client(max_active=1) as (client, _):
        first = create_session(client)
        second = client.post(
            "/voice/sessions",
            json={
                "language": "en",
                "consent": {"accepted": True, "version": "training-v1"},
            },
        )
        assert second.status_code == 429
        client.post(
            f"/voice/sessions/{first['session_id']}/end",
            headers=bearer(first["call_token"]),
        )


def test_call_credentials_are_bearer_scoped_incident_bound_and_redacted():
    with api_client() as (client, _):
        first = create_session(client)
        second = create_session(client)
        first_url = f"/voice/sessions/{first['session_id']}"
        second_url = f"/voice/sessions/{second['session_id']}"

        assert client.get(first_url).status_code == 401
        assert client.get(second_url, headers=bearer(first["call_token"])).status_code == 401
        status_response = client.get(first_url, headers=bearer(first["call_token"])).json()
        assert set(status_response) == {
            "session_id",
            "status",
            "created_at",
            "updated_at",
            "expires_at",
        }
        assert "transcript" not in json.dumps(status_response)
        injection = client.post(
            f"{first_url}/transcripts",
            headers=bearer(first["call_token"]),
            json={"text": "must not be accepted", "final": True},
        )
        assert injection.status_code == 404

        for created in (first, second):
            client.post(
                f"/voice/sessions/{created['session_id']}/end",
                headers=bearer(created["call_token"]),
            )


def test_audio_ticket_is_short_lived_scoped_and_consumed_once():
    with api_client() as (client, _):
        app.dependency_overrides[get_voice_gateway] = FakeGateway
        created = create_session(client)
        session_id = created["session_id"]
        ticket_response = client.post(
            f"/voice/sessions/{session_id}/socket-ticket",
            headers=bearer(created["call_token"]),
        )
        assert ticket_response.status_code == 200
        ticket = ticket_response.json()["ticket"]

        with pytest.raises(WebSocketDisconnect) as wrong_origin:
            with client.websocket_connect(
                f"/voice/sessions/{session_id}/audio?ticket={ticket}",
                headers={"origin": "https://attacker.invalid"},
            ):
                pass
        assert wrong_origin.value.code == 1008

        with client.websocket_connect(
            f"/voice/sessions/{session_id}/audio?ticket={ticket}",
            headers={"origin": "http://localhost:3000"},
        ) as websocket:
            assert websocket.receive_json()["type"] == "test.connected"

        with pytest.raises(WebSocketDisconnect) as denied:
            with client.websocket_connect(
                f"/voice/sessions/{session_id}/audio?ticket={ticket}",
                headers={"origin": "http://localhost:3000"},
            ):
                pass
        assert denied.value.code == 1008
        client.post(
            f"/voice/sessions/{session_id}/end",
            headers=bearer(created["call_token"]),
        )


def test_dispatcher_routes_enforce_auth_and_stop_is_idempotent():
    with api_client() as (client, repository):
        created = create_session(client)
        session_id = created["session_id"]

        assert client.get("/dispatch/incidents").status_code == 401
        assert client.get(
            "/dispatch/incidents", headers=bearer("non-dispatcher-token")
        ).status_code == 403

        headers = bearer("dispatcher-token")
        listed = client.get("/dispatch/incidents", headers=headers)
        assert listed.status_code == 200
        assert listed.json()[0]["id"] == session_id
        detail = client.get(f"/dispatch/incidents/{session_id}", headers=headers)
        assert detail.status_code == 200
        assert set(detail.json()) == {
            "incident",
            "final_turns",
            "actions",
            "retrieval_attempts",
        }
        assert detail.json()["incident"]["language"] == "en"
        assert detail.json()["incident"]["consent_version"] == "training-v1"
        assert detail.json()["incident"]["consent_accepted_at"]
        assert detail.json()["incident"]["closure_reason"] is None

        first_stop = client.post(
            f"/dispatch/incidents/{session_id}/stop-agent", headers=headers
        )
        second_stop = client.post(
            f"/dispatch/incidents/{session_id}/stop-agent", headers=headers
        )
        assert first_stop.status_code == second_stop.status_code == 200
        assert first_stop.json()["status"] == second_stop.json()["status"] == "killed"
        assert first_stop.json()["stopped"] is True
        actions = repository._actions.values()
        stop_actions = [action for action in actions if action.action_type == "stop_agent"]
        assert len(stop_actions) == 1
        assert stop_actions[0].idempotency_key == "dispatcher:stop-agent"
        assert stop_actions[0].details == {"principal_subject": "test-user"}
        assert stop_actions[0].status.value == "completed"
        assert stop_actions[0].result == {"stopped": True, "status": "killed"}
        events = [
            event for event in repository._events if event.incident_id == UUID(session_id)
        ]
        assert sum(
            event.event_type == "agent_action.reserved"
            and event.data["action_type"] == "stop_agent"
            for event in events
        ) == 1

        stopped_detail = client.get(
            f"/dispatch/incidents/{session_id}", headers=headers
        ).json()
        assert stopped_detail["incident"]["closure_reason"] == "dispatcher_killed"


def test_stop_agent_does_not_claim_an_already_closed_incident_was_stopped():
    with api_client() as (client, _):
        created = create_session(client)
        session_id = created["session_id"]
        client.post(
            f"/voice/sessions/{session_id}/end",
            headers=bearer(created["call_token"]),
        )

        response = client.post(
            f"/dispatch/incidents/{session_id}/stop-agent",
            headers=bearer("dispatcher-token"),
        )

        assert response.status_code == 200
        assert response.json()["status"] == "closed"
        assert response.json()["stopped"] is False


def test_dispatcher_can_search_and_audit_location_selection():
    candidate = LocationCandidate(
        mapbox_id="atria-id",
        name="Atria Shopping Gallery",
        full_address="Atria Shopping Gallery, Damansara Jaya, Selangor, Malaysia",
        feature_type="poi",
        latitude=3.1279,
        longitude=101.6168,
        score=1.0,
    )
    location_agent = StubLocationSearch(candidate)
    with api_client(location_agent=location_agent) as (client, repository):
        created = create_session(client)
        incident_id = created["incident_id"]
        headers = bearer("dispatcher-token")

        search = client.get(
            f"/dispatch/incidents/{incident_id}/locations/search",
            params={"q": "Atria Mall Damansara"},
            headers=headers,
        )
        assert search.status_code == 200
        assert search.json()["candidates"][0]["mapbox_id"] == "atria-id"

        selected = client.post(
            f"/dispatch/incidents/{incident_id}/locations/select",
            headers={**headers, "Content-Type": "application/json"},
            json={
                "query": "Atria Mall Damansara",
                "mapbox_id": "atria-id",
                "idempotency_key": "manual-1",
            },
        )
        assert selected.status_code == 200
        incident = repository._incidents[UUID(incident_id)]
        assert incident.location_status == "manually_confirmed"
        assert incident.location_source == "dispatcher"
        assert incident.geocoded_address == candidate.full_address
        action = repository._actions[(UUID(incident_id), "dispatcher:location:manual-1")]
        assert action.status.value == "completed"


def test_sse_formatter_has_durable_id_event_and_json_data():
    incident_id = uuid4()
    event = IncidentEvent(
        id=17,
        incident_id=incident_id,
        event_type="incident.created",
        data={"safe": True},
        created_at=datetime(2026, 7, 17, tzinfo=UTC),
    )
    formatted = _format_sse(event)
    assert formatted.startswith("id: 17\nevent: incident.created\ndata: ")
    assert formatted.endswith("\n\n")
    payload = json.loads(formatted.split("data: ", 1)[1])
    assert payload["incident_id"] == str(incident_id)
    assert payload["data"] == {"safe": True}


def test_voice_readiness_remains_public():
    with api_client() as (client, _):
        app.dependency_overrides[get_voice_gateway] = FakeGateway
        response = client.get("/voice/readiness")
        assert response.status_code == 200
        assert response.json()["ready"] is True
        assert response.json()["persistence_ready"] is True


def test_voice_readiness_rejects_unavailable_persistence():
    with api_client(repository=UnavailableRepository()) as (client, _):
        app.dependency_overrides[get_voice_gateway] = FakeGateway

        response = client.get("/voice/readiness")

        assert response.status_code == 503
        assert response.json()["ready"] is False
        assert response.json()["persistence_ready"] is False
        assert response.json()["issues"] == ["persistence_unavailable"]


def test_unavailable_persistence_returns_503_for_session_creation():
    with api_client(repository=UnavailableRepository()) as (client, _):
        response = client.post(
            "/voice/sessions",
            json={
                "language": "en",
                "consent": {"accepted": True, "version": "training-v1"},
            },
        )

        assert response.status_code == 503
        assert response.json() == {"detail": "Incident persistence is unavailable."}


def test_event_stream_rejects_unavailable_persistence_before_streaming():
    with api_client(repository=UnavailableRepository()) as (client, _):
        response = client.get(
            "/dispatch/events?cursor=0", headers=bearer("dispatcher-token")
        )

        assert response.status_code == 503
        assert response.json() == {"detail": "Incident persistence is unavailable."}


def test_archive_requires_dispatcher_and_terminal_incident():
    archive_repository = FakeArchiveRepository()
    with api_client(archive_repository=archive_repository) as (client, _):
        created = create_session(client)
        url = f"/dispatch/incidents/{created['incident_id']}/archive"

        assert client.post(url).status_code == 401
        assert client.post(url, headers=bearer("non-dispatcher-token")).status_code == 403
        response = client.post(url, headers=bearer("dispatcher-token"))

        assert response.status_code == 409
        assert archive_repository.inputs == []


def test_terminal_archive_is_structured_and_idempotent():
    archive_repository = FakeArchiveRepository()
    with api_client(archive_repository=archive_repository) as (client, repository):
        created = create_session(client, "ms")
        incident_id = UUID(created["incident_id"])
        client.post(
            f"/voice/sessions/{incident_id}/end",
            headers=bearer(created["call_token"]),
        )
        incident = repository._incidents[incident_id]
        repository._incidents[incident_id] = replace(
            incident,
            caller_reported_name="Nur",
            caller_reported_location="Blok C tingkat tujuh",
            caller_reported_callback="0123456789",
            sop_id="FIR-001-BUILDING-FIRE",
        )
        url = f"/dispatch/incidents/{incident_id}/archive"

        first = client.post(url, headers=bearer("dispatcher-token"))
        second = client.post(url, headers=bearer("dispatcher-token"))

        assert first.status_code == second.status_code == 200
        assert first.json()["created"] is True
        assert second.json()["created"] is False
        assert first.json()["archived"] is True
        assert len(archive_repository.rows) == 1
        archived_input = archive_repository.inputs[0]
        assert archived_input.caller_reported_name == "Nur"
        assert archived_input.caller_reported_location == "Blok C tingkat tujuh"
        assert archived_input.caller_reported_callback == "0123456789"
        assert archived_input.sop_id == "FIR-001-BUILDING-FIRE"
        assert archived_input.language == "ms"
        assert archived_input.dispatcher_subject == "test-user"


def test_archive_outage_is_sanitized_and_retryable():
    with api_client(
        archive_repository=UnavailableArchiveRepository()
    ) as (client, _):
        created = create_session(client)
        incident_id = created["incident_id"]
        client.post(
            f"/voice/sessions/{incident_id}/end",
            headers=bearer(created["call_token"]),
        )

        response = client.post(
            f"/dispatch/incidents/{incident_id}/archive",
            headers=bearer("dispatcher-token"),
        )

        assert response.status_code == 503
        assert response.json() == {
            "detail": "Incident archive storage is unavailable."
        }
    get_archive_repository,
