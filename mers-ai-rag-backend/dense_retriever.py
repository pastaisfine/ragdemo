import hashlib
import json
import math
import os
from functools import lru_cache
from time import perf_counter
from typing import Any

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from observability import log_event
from skill_cards import (
    DOCUMENT_TASK_TYPE,
    EMBEDDING_ARTIFACT_PATH,
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    QUERY_TASK_TYPE,
    canonical_json_bytes,
    embedding_source_sha256,
    load_incident_skill_cards,
)


load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")


def _normalized(vector: list[float]) -> tuple[float, ...]:
    if len(vector) != EMBEDDING_DIMENSIONS:
        raise ValueError("SOP embedding dimension does not match the local index")
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in vector):
        raise ValueError("SOP embedding contains an invalid value")
    norm = math.sqrt(math.fsum(value * value for value in vector))
    if norm <= 0:
        raise ValueError("SOP embedding has zero norm")
    return tuple(value / norm for value in vector)


@lru_cache(maxsize=1)
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        api_key=GEMINI_API_KEY,
        task_type=QUERY_TASK_TYPE,
    )


@lru_cache(maxsize=256)
def embed_query_cached(query: str) -> list[float]:
    """Cache Gemini embeddings per normalized query so repeated caller phrases skip the API call."""
    return get_embeddings().embed_query(query, task_type=QUERY_TASK_TYPE)


@lru_cache(maxsize=1)
def load_local_index() -> tuple[tuple[str, tuple[float, ...]], ...]:
    if not EMBEDDING_ARTIFACT_PATH.exists():
        raise ValueError(
            f"Local SOP embedding artifact is missing: {EMBEDDING_ARTIFACT_PATH.name}"
        )
    artifact = json.loads(EMBEDDING_ARTIFACT_PATH.read_text(encoding="utf-8"))
    payload_hash = artifact.pop("payload_sha256", None)
    actual_payload_hash = hashlib.sha256(canonical_json_bytes(artifact)).hexdigest()
    if payload_hash != actual_payload_hash:
        raise ValueError("Local SOP embedding artifact checksum is invalid")
    expected = {
        "schema": "mers-ai-sop-embeddings",
        "schema_version": 1,
        "embedding_text_version": 1,
        "model": EMBEDDING_MODEL,
        "document_task_type": DOCUMENT_TASK_TYPE,
        "query_task_type": QUERY_TASK_TYPE,
        "dimensions": EMBEDDING_DIMENSIONS,
        "normalized": True,
        "source_sha256": embedding_source_sha256(),
    }
    for key, value in expected.items():
        if artifact.get(key) != value:
            raise ValueError(f"Local SOP embedding artifact has invalid {key}")

    card_ids = {card["sop_id"] for card in load_incident_skill_cards()}
    vectors = artifact.get("vectors")
    if not isinstance(vectors, list) or len(vectors) != len(card_ids):
        raise ValueError("Local SOP embedding artifact has the wrong vector count")
    loaded: list[tuple[str, tuple[float, ...]]] = []
    seen: set[str] = set()
    for row in vectors:
        if not isinstance(row, dict) or not isinstance(row.get("sop_id"), str):
            raise ValueError("Local SOP embedding artifact contains an invalid row")
        sop_id = row["sop_id"]
        if sop_id in seen:
            raise ValueError("Local SOP embedding artifact contains duplicate SOP IDs")
        seen.add(sop_id)
        embedding = row.get("embedding")
        if not isinstance(embedding, list):
            raise ValueError("Local SOP embedding artifact contains an invalid vector")
        unit = _normalized(embedding)
        if abs(math.sqrt(math.fsum(value * value for value in embedding)) - 1.0) > 1e-4:
            raise ValueError("Local SOP embedding artifact vectors are not normalized")
        loaded.append((sop_id, unit))
    if seen != card_ids:
        raise ValueError("Local SOP embedding artifact does not match the incident cards")
    return tuple(sorted(loaded))


def _local_vector_search(embedding: list[float], k: int) -> list[tuple[str, float]]:
    query = _normalized(embedding)
    ranked = []
    for sop_id, document in load_local_index():
        similarity = math.fsum(
            query_value * document_value
            for query_value, document_value in zip(query, document, strict=True)
        )
        distance = max(0.0, min(2.0, 1.0 - similarity))
        ranked.append((sop_id, distance))
    ranked.sort(key=lambda item: (item[1], item[0]))
    return ranked[:k]


def dense_retrieve(
    query: str, k: int = 5, request_id: str | None = None
) -> list[dict[str, Any]]:
    timer = perf_counter()
    embedding_timer = perf_counter()
    embedding = embed_query_cached(query)
    embedding_ms = round((perf_counter() - embedding_timer) * 1000, 2)
    scan_timer = perf_counter()
    results = _local_vector_search(embedding, k)
    local_scan_ms = round((perf_counter() - scan_timer) * 1000, 2)
    cards = {card["sop_id"]: card for card in load_incident_skill_cards()}

    dense_results = []
    for rank, (sop_id, distance) in enumerate(results, start=1):
        card = cards[sop_id]
        dense_results.append(
            {
                "rank": rank,
                "distance_score": distance,
                "sop_id": sop_id,
                "skill_name": card["skill_name"],
                "emergency_type": card["emergency_type"],
                "priority_level": card["priority_level"],
                "full_sop_ref": card["full_sop_ref"],
                "summary": card["summary"],
                "high_signal_phrases": card["high_signal_phrases"],
                "supporting_phrases": card["supporting_phrases"],
                "required_any": card["required_any"],
                "ambiguity_phrases": card["ambiguity_phrases"],
            }
        )

    log_event(
        "dense_retrieval",
        request_id=request_id,
        duration_ms=round((perf_counter() - timer) * 1000, 2),
        embedding_ms=embedding_ms,
        local_scan_ms=local_scan_ms,
        result_count=len(dense_results),
        top_sop_id=dense_results[0]["sop_id"] if dense_results else None,
        top_distance=dense_results[0]["distance_score"] if dense_results else None,
        second_distance=(
            dense_results[1]["distance_score"] if len(dense_results) > 1 else None
        ),
    )
    return dense_results
