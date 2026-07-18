import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any


DATA_DIR = Path(__file__).parent / "data"
SKILL_CARDS_PATH = DATA_DIR / "sop_skill_cards.jsonl"
RETRIEVAL_SIGNALS_PATH = DATA_DIR / "retrieval_signals.json"
EMBEDDING_ARTIFACT_PATH = DATA_DIR / "sop_skill_card_embeddings.v1.json"
EMBEDDING_MODEL = "models/gemini-embedding-001"
EMBEDDING_DIMENSIONS = 3072
DOCUMENT_TASK_TYPE = "RETRIEVAL_DOCUMENT"
QUERY_TASK_TYPE = "RETRIEVAL_QUERY"


@lru_cache(maxsize=1)
def load_retrieval_config() -> dict[str, Any]:
    return json.loads(RETRIEVAL_SIGNALS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_incident_skill_cards() -> tuple[dict[str, Any], ...]:
    rows: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(
        SKILL_CARDS_PATH.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        sop_id = row.get("sop_id")
        if not sop_id:
            raise ValueError(f"Missing sop_id on skill-card line {line_number}")
        if sop_id in rows:
            raise ValueError(f"Duplicate skill-card SOP ID: {sop_id}")
        rows[sop_id] = row

    signals = load_retrieval_config().get("sops", {})
    missing_cards = sorted(set(signals) - set(rows))
    if missing_cards:
        raise ValueError(f"Retrieval signals reference missing cards: {missing_cards}")

    incident_cards = []
    required_fields = (
        "high_signal_phrases",
        "supporting_phrases",
        "required_any",
        "ambiguity_phrases",
    )
    for sop_id, signal_config in signals.items():
        missing_fields = [field for field in required_fields if field not in signal_config]
        if missing_fields:
            raise ValueError(f"{sop_id} is missing retrieval fields: {missing_fields}")
        incident_cards.append({**rows[sop_id], **signal_config, "retrieval_role": "incident"})

    if len(incident_cards) != 23:
        raise ValueError(f"Expected 23 incident SOPs, found {len(incident_cards)}")

    return tuple(incident_cards)


def normalize_retrieval_query(query: str) -> str:
    normalized = query.lower().replace("’", "'")
    normalized = re.sub(r"[^a-z0-9+'-]+", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    aliases = load_retrieval_config().get("aliases", {})
    for source, replacement in sorted(aliases.items(), key=lambda item: -len(item[0])):
        normalized = re.sub(
            rf"(?<![a-z0-9]){re.escape(source.lower())}(?![a-z0-9])",
            replacement.lower(),
            normalized,
        )
    return normalized


def build_embedding_text(card: dict[str, Any]) -> str:
    phrases = list(
        dict.fromkeys(card["high_signal_phrases"] + card["supporting_phrases"])
    )
    return "\n".join(
        (
            f"SOP: {card['skill_name']}",
            f"Summary: {card['summary']}",
            f"Caller trigger phrases: {', '.join(phrases)}",
        )
    )


def embedding_source_payload() -> list[dict[str, str]]:
    return [
        {"sop_id": card["sop_id"], "text": build_embedding_text(card)}
        for card in sorted(load_incident_skill_cards(), key=lambda item: item["sop_id"])
    ]


def canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def embedding_source_sha256() -> str:
    return hashlib.sha256(canonical_json_bytes(embedding_source_payload())).hexdigest()
