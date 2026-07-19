from __future__ import annotations

import asyncio
import math
import os
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, Sequence, runtime_checkable

import httpx
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ConfigDict, Field

_MAPBOX_SEARCH_URL = "https://api.mapbox.com/search/searchbox/v1/forward"
_MALAYSIA_COUNTRY_CODE = "MY"
_MALAYSIA_BBOX = (99.5, 0.8, 119.5, 7.5)
_GEMINI_MODEL = "gemini-3.5-flash"
_LLM_TIMEOUT_SECONDS = 2.2
_SEARCH_TIMEOUT_SECONDS = 1.5
_STRONG_MATCH_SCORE = 0.9
_SEARCH_TYPES = "poi,address,street,place,locality,neighborhood"
_GENERIC_LOCATION_WORDS = frozenset(
    {
        "at",
        "the",
        "near",
        "in",
    }
)
_LOCATION_TOKEN_ALIASES = {
    "gallery": "mall",
    "shopping": "mall",
    "jalan": "road",
    "street": "road",
    "lorong": "lane",
}


class LocationResolutionError(RuntimeError):
    """Raised when location search cannot complete due to provider failure."""


class CorrectionStatus(StrEnum):
    NORMALIZED = "normalized"
    UNCHANGED = "unchanged"
    SKIPPED = "skipped"


class LocationMatchStatus(StrEnum):
    CONFIRMED = "confirmed"
    NEEDS_CONFIRMATION = "needs_confirmation"
    NEEDS_REPEAT = "needs_repeat"


@dataclass(frozen=True, slots=True)
class CorrectionResult:
    value: str
    status: CorrectionStatus
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class LocationCandidate:
    mapbox_id: str
    name: str
    full_address: str
    feature_type: str
    latitude: float
    longitude: float
    score: float


@dataclass(frozen=True, slots=True)
class LocationResult:
    status: LocationMatchStatus
    normalized_text: str
    correction_status: CorrectionStatus
    candidate: LocationCandidate | None = None
    reason: str | None = None

    @property
    def confirmed(self) -> bool:
        return self.status is LocationMatchStatus.CONFIRMED

    @property
    def latitude(self) -> float | None:
        return self.candidate.latitude if self.candidate else None

    @property
    def longitude(self) -> float | None:
        return self.candidate.longitude if self.candidate else None

    @property
    def full_address(self) -> str | None:
        return self.candidate.full_address if self.candidate else None

    @property
    def corrected_text(self) -> str | None:
        return (
            self.normalized_text
            if self.correction_status is CorrectionStatus.NORMALIZED
            else None
        )


@runtime_checkable
class LocationCorrector(Protocol):
    async def correct(
        self, raw_location: str, partial_transcripts: Sequence[str] = ()
    ) -> CorrectionResult: ...


class _CorrectionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = Field(
        description=(
            "The normalized Malaysian location supported by the transcript evidence, "
            "or null when the evidence is not location-like."
        )
    )


class GeminiLocationCorrector:
    """One bounded, evidence-based normalization attempt for Malaysian locations."""

    def __init__(
        self,
        *,
        model_name: str | None = None,
        timeout_seconds: float = _LLM_TIMEOUT_SECONDS,
        structured_model: Any | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._model_name = model_name or os.getenv("GEMINI_CHAT_MODEL", _GEMINI_MODEL)
        self._timeout_seconds = timeout_seconds
        self._structured_model = structured_model

    @staticmethod
    def available() -> bool:
        return bool(os.getenv("GEMINI_API_KEY"))

    def _get_structured_model(self) -> Any:
        if self._structured_model is None:
            model = ChatGoogleGenerativeAI(
                model=self._model_name,
                google_api_key=os.getenv("GEMINI_API_KEY"),
                temperature=0,
                retries=0,
                # Gemini rejects manually configured deadlines below 10 seconds.
                # asyncio.wait_for still enforces our tighter latency budget.
                request_timeout=max(10.0, self._timeout_seconds),
                thinking_level="minimal",
            )
            self._structured_model = model.with_structured_output(
                _CorrectionPayload, method="json_schema"
            )
        return self._structured_model

    async def correct(
        self, raw_location: str, partial_transcripts: Sequence[str] = ()
    ) -> CorrectionResult:
        try:
            payload = await asyncio.wait_for(
                self._get_structured_model().ainvoke(
                    self._prompt(raw_location, partial_transcripts)
                ),
                timeout=self._timeout_seconds,
            )
            if not isinstance(payload, _CorrectionPayload):
                payload = _CorrectionPayload.model_validate(payload)
        except asyncio.TimeoutError:
            return CorrectionResult(
                raw_location, CorrectionStatus.SKIPPED, "normalization_timeout"
            )
        except Exception:
            return CorrectionResult(
                raw_location, CorrectionStatus.SKIPPED, "normalization_unavailable"
            )

        value = (payload.value or "").strip()
        if not value:
            return CorrectionResult(raw_location, CorrectionStatus.UNCHANGED)
        status = (
            CorrectionStatus.UNCHANGED
            if _normalize_text(value) == _normalize_text(raw_location)
            else CorrectionStatus.NORMALIZED
        )
        return CorrectionResult(value, status)

    @staticmethod
    def _prompt(
        raw_location: str, partial_transcripts: Sequence[str]
    ) -> list[tuple[str, str]]:
        partials = "\n".join(
            f"- {value}" for value in partial_transcripts[-3:] if value.strip()
        )
        evidence = f"Final transcript: {raw_location}"
        if partials:
            evidence += f"\nEarlier partial hypotheses:\n{partials}"
        return [
            (
                "system",
                "Normalize one caller-stated Malaysian place, landmark, mall, street, "
                "or address from speech-to-text evidence into its likely official "
                "searchable name. Expand well-known colloquial place aliases when "
                "confident. Correct likely homophones and spelling only when supported "
                "by that evidence. Never invent a location. "
                "Return null when the evidence is not location-like or is unrelated "
                "emergency terminology. Return only the declared structured schema.",
            ),
            ("human", evidence),
        ]


class LocationAgent:
    """Normalize caller evidence, then search Malaysian POIs and addresses."""

    def __init__(
        self,
        *,
        mapbox_api_key: str | None = None,
        corrector: LocationCorrector | None = None,
        search_timeout_seconds: float = _SEARCH_TIMEOUT_SECONDS,
    ) -> None:
        if search_timeout_seconds <= 0:
            raise ValueError("search_timeout_seconds must be positive")
        self._mapbox_api_key = mapbox_api_key or os.getenv("MAPBOX_API_KEY")
        self._corrector = corrector
        self._search_timeout = search_timeout_seconds

    async def resolve(
        self, raw_location: str, partial_transcripts: Sequence[str] = ()
    ) -> LocationResult:
        correction = await self._normalize(raw_location, partial_transcripts)
        candidates = await self.search_candidates(correction.value)
        if not candidates:
            return LocationResult(
                status=LocationMatchStatus.NEEDS_REPEAT,
                normalized_text=correction.value,
                correction_status=correction.status,
                reason="no_malaysia_match",
            )

        candidate = candidates[0]
        strong = (
            candidate.feature_type in {"poi", "address"}
            and candidate.score >= _STRONG_MATCH_SCORE
        )
        return LocationResult(
            status=(
                LocationMatchStatus.CONFIRMED
                if strong
                else LocationMatchStatus.NEEDS_CONFIRMATION
            ),
            normalized_text=correction.value,
            correction_status=correction.status,
            candidate=candidate,
            reason=None if strong else "weak_or_coarse_match",
        )

    async def search_candidates(self, query: str) -> tuple[LocationCandidate, ...]:
        if not self._mapbox_api_key:
            raise LocationResolutionError("MAPBOX_API_KEY is not configured")
        params = {
            "q": query,
            "country": "MY",
            "types": _SEARCH_TYPES,
            "language": "en",
            "limit": "5",
            "auto_complete": "true",
            "access_token": self._mapbox_api_key,
        }
        payload = await self._search_payload(params)

        features = payload.get("features") if isinstance(payload, dict) else None
        if not isinstance(features, list):
            raise LocationResolutionError("Mapbox returned an invalid location response")
        candidates = [
            candidate
            for feature in features
            if isinstance(feature, dict)
            if (candidate := _candidate_from_feature(query, feature)) is not None
        ]
        return tuple(sorted(candidates, key=lambda item: item.score, reverse=True))

    async def _search_payload(self, params: dict[str, str]) -> dict[str, Any]:
        try:
            timeout = httpx.Timeout(self._search_timeout)
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(_MAPBOX_SEARCH_URL, params=params)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LocationResolutionError("Mapbox location search failed") from exc
        if not isinstance(payload, dict):
            raise LocationResolutionError("Mapbox returned an invalid location response")
        return payload

    async def _normalize(
        self, raw_location: str, partial_transcripts: Sequence[str]
    ) -> CorrectionResult:
        if self._corrector is None:
            return CorrectionResult(
                raw_location, CorrectionStatus.SKIPPED, "normalizer_not_configured"
            )
        return await self._corrector.correct(raw_location, partial_transcripts)


def _normalize_text(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _meaningful_tokens(value: str) -> set[str]:
    return {
        _LOCATION_TOKEN_ALIASES.get(token, token)
        for token in _normalize_text(value).split()
        if token not in _GENERIC_LOCATION_WORDS
    }


def _candidate_score(query: str, name: str, full_address: str) -> float:
    normalized_query = _normalize_text(query)
    normalized_name = _normalize_text(name)
    if normalized_query and normalized_query == normalized_name:
        return 1.0
    query_tokens = _meaningful_tokens(query)
    if not query_tokens:
        return 0.0
    candidate_tokens = _meaningful_tokens(f"{name} {full_address}")
    coverage = len(query_tokens & candidate_tokens) / len(query_tokens)
    if len(query_tokens) == 1 and coverage == 1:
        return 0.7
    name_tokens = _meaningful_tokens(name)
    name_precision = (
        len(query_tokens & name_tokens) / len(name_tokens) if name_tokens else 0.0
    )
    return 0.55 * coverage + 0.45 * name_precision


def _candidate_from_feature(
    query: str, feature: dict[str, Any]
) -> LocationCandidate | None:
    properties = feature.get("properties")
    geometry = feature.get("geometry")
    if not isinstance(properties, dict) or not isinstance(geometry, dict):
        return None
    context = properties.get("context")
    if not isinstance(context, dict):
        return None
    country = context.get("country")
    if not isinstance(country, dict) or country.get("country_code") != _MALAYSIA_COUNTRY_CODE:
        return None
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None
    try:
        longitude = float(coordinates[0])
        latitude = float(coordinates[1])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(longitude) and math.isfinite(latitude)):
        return None
    min_lng, min_lat, max_lng, max_lat = _MALAYSIA_BBOX
    if not (min_lng <= longitude <= max_lng and min_lat <= latitude <= max_lat):
        return None

    name = str(properties.get("name_preferred") or properties.get("name") or "").strip()
    if not name:
        return None
    full_address = str(
        properties.get("full_address")
        or ", ".join(
            value
            for value in (name, properties.get("place_formatted"))
            if isinstance(value, str) and value
        )
    ).strip()
    return LocationCandidate(
        mapbox_id=str(properties.get("mapbox_id") or feature.get("id") or ""),
        name=name,
        full_address=full_address or name,
        feature_type=str(properties.get("feature_type") or ""),
        latitude=latitude,
        longitude=longitude,
        score=_candidate_score(query, name, full_address),
    )
