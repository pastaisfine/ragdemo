from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from conversation.models import Language
from conversation.orchestrator import ConversationOrchestrator
from conversation.retrieval import RetrievalResult
from location.agent import (
    CorrectionResult,
    CorrectionStatus,
    GeminiLocationCorrector,
    LocationAgent,
    LocationCandidate,
    LocationMatchStatus,
    LocationResolutionError,
    LocationResult,
)
from persistence import InMemoryIncidentRepository
from tests.test_conversation_runtime import (
    CONSENT_ACCEPTED_AT,
    ControlledRetrievalService,
    drain_and_expect_listen,
    expect_speak,
)


def _feature(
    name: str,
    address: str,
    *,
    feature_type: str = "poi",
    longitude: float = 101.6168,
    latitude: float = 3.1279,
    country_code: str = "MY",
    mapbox_id: str = "atria-id",
) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
        "properties": {
            "mapbox_id": mapbox_id,
            "name": name,
            "feature_type": feature_type,
            "full_address": address,
            "context": {
                "country": {"country_code": country_code, "name": "Malaysia"}
            },
        },
    }


class StubCorrector:
    def __init__(self, result: CorrectionResult) -> None:
        self.result = result
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    async def correct(self, raw_location: str, partial_transcripts=()):
        self.calls.append((raw_location, tuple(partial_transcripts)))
        return self.result


@pytest.mark.asyncio
async def test_atria_poi_is_strong_and_auto_confirmed():
    corrector = StubCorrector(
        CorrectionResult("Atria Mall Damansara", CorrectionStatus.UNCHANGED)
    )
    agent = LocationAgent(mapbox_api_key="test-key", corrector=corrector)
    payload = {
        "type": "FeatureCollection",
        "features": [
            _feature(
                "Atria Shopping Gallery",
                "Atria Shopping Gallery, Damansara Jaya, Selangor, Malaysia",
            )
        ],
    }
    with patch.object(agent, "_search_payload", AsyncMock(return_value=payload)):
        result = await agent.resolve("Atria Mall Damansara")

    assert result.status is LocationMatchStatus.CONFIRMED
    assert result.candidate is not None
    assert result.candidate.feature_type == "poi"
    assert result.candidate.score >= 0.75


@pytest.mark.asyncio
async def test_keyword_stuffed_poi_is_not_auto_confirmed():
    corrector = StubCorrector(
        CorrectionResult("Atria Mall Damansara", CorrectionStatus.UNCHANGED)
    )
    agent = LocationAgent(mapbox_api_key="test-key", corrector=corrector)
    payload = {
        "type": "FeatureCollection",
        "features": [
            _feature(
                "AS 1-6pax Atria Mall Cozy Studio 2QBeds Damansara - One-Bedroom Apartment",
                "Petaling Jaya, 47400, Malaysia",
                mapbox_id="lodging-id",
            )
        ],
    }
    with patch.object(agent, "_search_payload", AsyncMock(return_value=payload)):
        result = await agent.resolve("Atria Mall Damansara")

    assert result.status is LocationMatchStatus.NEEDS_CONFIRMATION
    assert result.candidate is not None
    assert result.candidate.score < 0.75


@pytest.mark.asyncio
async def test_business_inside_normalized_venue_requires_confirmation():
    corrector = StubCorrector(
        CorrectionResult("Atria Shopping Gallery", CorrectionStatus.NORMALIZED)
    )
    agent = LocationAgent(mapbox_api_key="test-key", corrector=corrector)
    payload = {
        "type": "FeatureCollection",
        "features": [
            _feature(
                "Honor Atria Shopping Gallery",
                "G19, Petaling Jaya, 47400, Malaysia",
                mapbox_id="child-poi-id",
            )
        ],
    }
    with patch.object(agent, "_search_payload", AsyncMock(return_value=payload)):
        result = await agent.resolve("Atria Mall Damansara")

    assert result.status is LocationMatchStatus.NEEDS_CONFIRMATION
    assert result.candidate is not None
    assert result.candidate.name == "Honor Atria Shopping Gallery"


@pytest.mark.asyncio
async def test_normalizer_receives_partial_evidence_before_search():
    corrector = StubCorrector(
        CorrectionResult("Atria Mall Damansara", CorrectionStatus.NORMALIZED)
    )
    agent = LocationAgent(mapbox_api_key="test-key", corrector=corrector)
    payload = {
        "type": "FeatureCollection",
        "features": [
            _feature(
                "Atria Shopping Gallery",
                "Atria Shopping Gallery, Damansara Jaya, Selangor, Malaysia",
            )
        ],
    }
    with patch.object(agent, "_search_payload", AsyncMock(return_value=payload)):
        result = await agent.resolve(
            "I am an AED on MERS 999",
            ("A tree a mall", "Atria mall Damansara"),
        )

    assert corrector.calls == [
        (
            "I am an AED on MERS 999",
            ("A tree a mall", "Atria mall Damansara"),
        )
    ]
    assert result.normalized_text == "Atria Mall Damansara"


@pytest.mark.asyncio
async def test_coarse_street_match_requires_confirmation():
    corrector = StubCorrector(
        CorrectionResult("Damansara", CorrectionStatus.UNCHANGED)
    )
    agent = LocationAgent(mapbox_api_key="test-key", corrector=corrector)
    payload = {
        "type": "FeatureCollection",
        "features": [
            _feature(
                "Damansara Road",
                "Damansara Road, Kuala Lumpur, Malaysia",
                feature_type="street",
            )
        ],
    }
    with patch.object(agent, "_search_payload", AsyncMock(return_value=payload)):
        result = await agent.resolve("Damansara")

    assert result.status is LocationMatchStatus.NEEDS_CONFIRMATION


@pytest.mark.asyncio
async def test_no_candidate_requires_repeat_and_non_malaysia_is_rejected():
    corrector = StubCorrector(
        CorrectionResult("London", CorrectionStatus.UNCHANGED)
    )
    agent = LocationAgent(mapbox_api_key="test-key", corrector=corrector)
    payload = {
        "type": "FeatureCollection",
        "features": [
            _feature(
                "London",
                "London, United Kingdom",
                country_code="GB",
                longitude=-0.1,
                latitude=51.5,
            )
        ],
    }
    with patch.object(agent, "_search_payload", AsyncMock(return_value=payload)):
        result = await agent.resolve("London")

    assert result.status is LocationMatchStatus.NEEDS_REPEAT
    assert result.candidate is None


@pytest.mark.asyncio
async def test_normalizer_timeout_falls_back_to_raw_once():
    model = AsyncMock(side_effect=asyncio.TimeoutError())
    corrector = GeminiLocationCorrector(
        structured_model=SimpleNamespace(ainvoke=model), timeout_seconds=0.01
    )
    result = await corrector.correct("Atria Mall Damansara")
    assert result.status is CorrectionStatus.SKIPPED
    assert result.value == "Atria Mall Damansara"
    assert model.await_count == 1


def test_gemini_provider_deadline_respects_minimum():
    model = MagicMock()
    with patch("location.agent.ChatGoogleGenerativeAI", return_value=model) as factory:
        GeminiLocationCorrector(timeout_seconds=1.2)._get_structured_model()

    assert factory.call_args.kwargs["request_timeout"] == 10.0
    assert factory.call_args.kwargs["thinking_level"] == "minimal"
    model.with_structured_output.assert_called_once()
    assert model.with_structured_output.call_args.kwargs == {"method": "json_schema"}


@pytest.mark.asyncio
async def test_missing_key_and_provider_error_are_typed(monkeypatch):
    monkeypatch.delenv("MAPBOX_API_KEY", raising=False)
    agent = LocationAgent(mapbox_api_key=None, corrector=None)
    with pytest.raises(LocationResolutionError):
        await agent.search_candidates("Atria")

    agent = LocationAgent(mapbox_api_key="test-key", corrector=None)
    with patch.object(
        agent,
        "_search_payload",
        AsyncMock(side_effect=LocationResolutionError("down")),
    ):
        with pytest.raises(LocationResolutionError):
            await agent.resolve("Atria")


class ControlledLocationAgent:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.pending: asyncio.Queue[asyncio.Future[LocationResult]] = asyncio.Queue()

    async def resolve(self, raw_location: str, partial_transcripts=()):
        self.calls.append((raw_location, tuple(partial_transcripts)))
        future = asyncio.get_running_loop().create_future()
        await self.pending.put(future)
        return await future

    async def complete(self, result: LocationResult) -> None:
        future = await self.pending.get()
        future.set_result(result)
        await asyncio.sleep(0)
        await asyncio.sleep(0)


async def _make_runtime(agent: ControlledLocationAgent):
    repo = InMemoryIncidentRepository()
    incident = await repo.create_incident(
        language="en",
        consent_version="training-v1",
        consent_accepted_at=CONSENT_ACCEPTED_AT,
    )
    retrieval = ControlledRetrievalService()
    runtime = ConversationOrchestrator(
        incident.id,
        repo,
        retrieval,
        language=Language.ENGLISH,
        location_agent=agent,
    )
    await runtime.start()
    return repo, retrieval, runtime


async def _drive_to_location(runtime, retrieval):
    greeting = await expect_speak(runtime, "system.training_greeting")
    await drain_and_expect_listen(runtime, greeting)
    assert await runtime.submit_final_stt("emergency", "heart attack")
    await retrieval.resolve(
        RetrievalResult(
            query="heart attack",
            strong=True,
            confidence="strong",
            reason="test",
            reason_code="test",
            sop_id="MED-CARDIAC-ARREST-001",
        )
    )
    name = await expect_speak(runtime, "intake.caller_name")
    await drain_and_expect_listen(runtime, name)
    assert await runtime.submit_final_stt("name", "Adam")
    location = await expect_speak(runtime, "intake.exact_location")
    await drain_and_expect_listen(runtime, location)


@pytest.mark.asyncio
async def test_callback_prompt_does_not_wait_for_location_provider():
    agent = ControlledLocationAgent()
    repo, retrieval, runtime = await _make_runtime(agent)
    await _drive_to_location(runtime, retrieval)

    assert await runtime.submit_finalized_stt(
        "location",
        "Atria Mall Damansara",
        partial_transcripts=("A tree a mall", "Atria Mall Damansara"),
    )
    callback = await asyncio.wait_for(runtime.next_outbound_command(), timeout=0.2)
    assert callback.template == "intake.callback_number"
    assert agent.calls == [
        (
            "Atria Mall Damansara",
            ("A tree a mall", "Atria Mall Damansara"),
        )
    ]
    incident = await repo.get_incident(runtime.incident_id)
    assert incident.location_status == "normalizing"
    await runtime.close()


@pytest.mark.asyncio
async def test_weak_candidate_is_hidden_until_confirmation_after_callback():
    agent = ControlledLocationAgent()
    repo, retrieval, runtime = await _make_runtime(agent)
    await _drive_to_location(runtime, retrieval)
    assert await runtime.submit_final_stt("location", "Damansara Road")
    callback = await expect_speak(runtime, "intake.callback_number")
    await drain_and_expect_listen(runtime, callback)

    candidate = LocationCandidate(
        mapbox_id="street-id",
        name="Damansara Road",
        full_address="Damansara Road, Kuala Lumpur, Malaysia",
        feature_type="street",
        latitude=3.13,
        longitude=101.63,
        score=1.0,
    )
    await agent.complete(
        LocationResult(
            status=LocationMatchStatus.NEEDS_CONFIRMATION,
            normalized_text="Damansara Road",
            correction_status=CorrectionStatus.UNCHANGED,
            candidate=candidate,
        )
    )
    incident = await repo.get_incident(runtime.incident_id)
    assert incident.latitude is None
    assert incident.location_status == "needs_confirmation"

    assert await runtime.submit_final_stt("callback", "0123456789")
    confirmation = await expect_speak(runtime, "location.confirm_candidate")
    await drain_and_expect_listen(runtime, confirmation)
    assert await runtime.submit_final_stt("confirm", "Yes")
    incident = await repo.get_incident(runtime.incident_id)
    assert incident.latitude == candidate.latitude
    assert incident.location_source == "caller_confirmed"
    await runtime.close()


@pytest.mark.asyncio
async def test_live_search_atria():
    key = os.getenv("MAPBOX_API_KEY")
    if not key:
        pytest.skip("MAPBOX_API_KEY not set; skipping live Search Box test")
    agent = LocationAgent(mapbox_api_key=key, corrector=None)
    result = await agent.resolve("Atria Mall Damansara")
    assert result.candidate is not None
    assert "Atria" in result.candidate.name
