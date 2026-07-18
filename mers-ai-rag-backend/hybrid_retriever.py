import os
import re
from time import perf_counter
from typing import Any, TypedDict

from dotenv import load_dotenv

from dense_retriever import dense_retrieve
from observability import log_event
from retrieve_full_sop import load_full_sop
from skill_cards import load_incident_skill_cards, normalize_retrieval_query


load_dotenv()

STRONG_DISTANCE_THRESHOLD = float(os.getenv("RAG_STRONG_DISTANCE_THRESHOLD", "0.35"))
ACCEPTABLE_DISTANCE_THRESHOLD = float(
    os.getenv("RAG_ACCEPTABLE_DISTANCE_THRESHOLD", "0.60")
)
MIN_DISTANCE_MARGIN = float(os.getenv("RAG_MIN_DISTANCE_MARGIN", "0.005"))

GENERIC_TRANSCRIPT_PATTERNS = (
    r"help",
    r"need help",
    r"something happened",
    r"emergency",
    r"it'?s urgent",
    r"come quick",
)


class ConfidenceDecision(TypedDict):
    confidence: str
    should_generate: bool
    reason: str
    reason_code: str


class RetrievalBundle(TypedDict):
    query: str
    normalized_query: str
    best_match: dict[str, Any] | None
    all_matches: list[dict[str, Any]]
    lexical_matches: list[dict[str, Any]]
    lexical_top_id: str | None
    lexical_ambiguous: bool
    full_sop: str | None
    retrieval_method: str
    retrieval_path: str
    retrieval_ms: float


def _contains_phrase(query: str, phrase: str) -> bool:
    normalized_phrase = normalize_retrieval_query(phrase)
    if not normalized_phrase:
        return False
    return bool(
        re.search(
            rf"(?<![a-z0-9]){re.escape(normalized_phrase)}(?![a-z0-9])",
            query,
        )
    )


def _matching_phrases(query: str, phrases: list[str]) -> list[str]:
    return [phrase for phrase in phrases if _contains_phrase(query, phrase)]


def lexical_retrieve(normalized_query: str) -> list[dict[str, Any]]:
    matches = []
    for card in load_incident_skill_cards():
        high_matches = _matching_phrases(
            normalized_query, card["high_signal_phrases"]
        )
        supporting_matches = _matching_phrases(
            normalized_query, card["supporting_phrases"]
        )
        required_matches = _matching_phrases(normalized_query, card["required_any"])
        ambiguity_matches = _matching_phrases(
            normalized_query, card["ambiguity_phrases"]
        )
        if not high_matches and not supporting_matches:
            continue

        required_satisfied = not card["required_any"] or bool(required_matches)
        trigger_score = (
            len(high_matches) * 3
            + len(supporting_matches)
            + (2 if required_matches else 0)
        )
        matches.append(
            {
                "sop_id": card["sop_id"],
                "skill_name": card["skill_name"],
                "emergency_type": card["emergency_type"],
                "priority_level": card["priority_level"],
                "full_sop_ref": card["full_sop_ref"],
                "summary": card["summary"],
                "trigger_score": trigger_score,
                "high_signal_matches": high_matches,
                "supporting_matches": supporting_matches,
                "required_matches": required_matches,
                "required_satisfied": required_satisfied,
                "ambiguity_matches": ambiguity_matches,
            }
        )

    matches.sort(
        key=lambda match: (
            -match["trigger_score"],
            -len(match["high_signal_matches"]),
            match["sop_id"],
        )
    )
    for rank, match in enumerate(matches, start=1):
        match["lexical_rank"] = rank
    return matches


def transcript_has_actionable_context(
    transcript: str, lexical_matches: list[dict[str, Any]] | None = None
) -> bool:
    normalized = normalize_retrieval_query(transcript)
    if any(re.fullmatch(pattern, normalized) for pattern in GENERIC_TRANSCRIPT_PATTERNS):
        return False
    token_count = len(re.findall(r"[a-z0-9]+", normalized))
    return (token_count >= 2 and bool(lexical_matches)) or token_count >= 4


def _reviewed_lexical_fast_match(
    normalized_query: str, lexical_matches: list[dict[str, Any]]
) -> dict[str, Any] | None:
    by_id = {match["sop_id"]: match for match in lexical_matches}
    cardiac = by_id.get("MED-CARDIAC-ARREST-001")
    cardiac_support = ("collapsed", "unconscious", "no response", "cpr")
    if (
        cardiac
        and cardiac["required_satisfied"]
        and not cardiac["ambiguity_matches"]
        and any(_contains_phrase(normalized_query, phrase) for phrase in cardiac_support)
    ):
        return cardiac

    fire = by_id.get("FIR-001-BUILDING-FIRE")
    if fire and fire["required_satisfied"] and not fire["ambiguity_matches"]:
        explicit_fire = any(
            _contains_phrase(normalized_query, phrase)
            for phrase in ("building fire", "house fire", "burning building")
        )
        smoke_entrapment = _contains_phrase(
            normalized_query, "smoke"
        ) and _contains_phrase(normalized_query, "trapped")
        if explicit_fire or smoke_entrapment:
            return fire

    road = by_id.get("TRA-001-ROAD-TRAFFIC-COLLISION")
    if road and road["required_satisfied"]:
        return road
    return None


def _lexical_result(match: dict[str, Any]) -> dict[str, Any]:
    return {
        "rank": 1,
        "distance_score": None,
        "sop_id": match["sop_id"],
        "skill_name": match["skill_name"],
        "emergency_type": match["emergency_type"],
        "priority_level": match["priority_level"],
        "full_sop_ref": match["full_sop_ref"],
        "summary": match["summary"],
    }


def retrieve_sop_bundle_hybrid(
    query: str, k: int = 5, request_id: str | None = None
) -> RetrievalBundle:
    timer = perf_counter()
    normalized_query = normalize_retrieval_query(query)
    lexical_matches = lexical_retrieve(normalized_query)
    fast_match = _reviewed_lexical_fast_match(normalized_query, lexical_matches)
    dense_matches = (
        []
        if fast_match is not None
        else dense_retrieve(normalized_query, k=k, request_id=request_id)
    )

    lexical_top_id = lexical_matches[0]["sop_id"] if lexical_matches else None
    lexical_ambiguous = bool(
        len(lexical_matches) > 1
        and lexical_matches[0]["trigger_score"]
        == lexical_matches[1]["trigger_score"]
        and len(lexical_matches[0]["high_signal_matches"])
        == len(lexical_matches[1]["high_signal_matches"])
    )
    if lexical_ambiguous:
        lexical_top_id = None

    best_match = _lexical_result(fast_match) if fast_match is not None else (
        dense_matches[0] if dense_matches else None
    )
    full_sop = None
    if best_match and best_match.get("full_sop_ref"):
        full_sop = load_full_sop(best_match["full_sop_ref"])

    elapsed_ms = round((perf_counter() - timer) * 1000, 2)
    log_event(
        "hybrid_retrieval",
        request_id=request_id,
        duration_ms=elapsed_ms,
        normalized_query_changed=normalized_query != query.lower().strip(),
        dense_top_id=best_match.get("sop_id") if best_match else None,
        lexical_top_id=lexical_top_id,
        lexical_ambiguous=lexical_ambiguous,
        retrieval_path="reviewed_lexical" if fast_match is not None else "local_semantic",
    )
    return {
        "query": query,
        "normalized_query": normalized_query,
        "best_match": best_match,
        "all_matches": dense_matches,
        "lexical_matches": lexical_matches,
        "lexical_top_id": lexical_top_id,
        "lexical_ambiguous": lexical_ambiguous,
        "full_sop": full_sop,
        "retrieval_method": "local_agreement_gated_hybrid",
        "retrieval_path": "reviewed_lexical" if fast_match is not None else "local_semantic",
        "retrieval_ms": elapsed_ms,
    }


def classify_hybrid_confidence(
    bundle: RetrievalBundle, transcript: str = ""
) -> ConfidenceDecision:
    best_match = bundle.get("best_match")
    if not best_match:
        return {
            "confidence": "very_weak",
            "should_generate": False,
            "reason": "No dense SOP match was found.",
            "reason_code": "no_dense_match",
        }

    lexical_matches = bundle.get("lexical_matches", [])
    if not transcript_has_actionable_context(transcript, lexical_matches):
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": "The transcript does not contain enough emergency context.",
            "reason_code": "not_actionable",
        }
    if bundle.get("retrieval_path") == "reviewed_lexical":
        return {
            "confidence": "acceptable",
            "should_generate": True,
            "reason": f"Reviewed trigger rules selected {best_match['sop_id']}.",
            "reason_code": "reviewed_lexical_rule",
        }

    all_matches = bundle.get("all_matches", [])
    distance = best_match.get("distance_score")
    second_distance = all_matches[1].get("distance_score") if len(all_matches) > 1 else None
    margin = (
        second_distance - distance
        if distance is not None and second_distance is not None
        else None
    )
    if distance is None or distance > ACCEPTABLE_DISTANCE_THRESHOLD:
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": f"Dense distance {distance!r} exceeds the acceptable threshold.",
            "reason_code": "dense_distance_too_high",
        }
    if margin is not None and margin < MIN_DISTANCE_MARGIN:
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": f"Dense top-two margin {margin:.4f} is too small.",
            "reason_code": "dense_margin_too_small",
        }
    if bundle.get("lexical_ambiguous"):
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": "Trigger matching produced tied SOP candidates.",
            "reason_code": "lexical_tie",
        }

    dense_top_id = best_match.get("sop_id")
    lexical_top_id = bundle.get("lexical_top_id")
    dense_lexical_match = next(
        (match for match in lexical_matches if match["sop_id"] == dense_top_id), None
    )

    if lexical_top_id and lexical_top_id != dense_top_id:
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": f"Dense selected {dense_top_id}, but triggers selected {lexical_top_id}.",
            "reason_code": "source_disagreement",
        }
    if dense_lexical_match and dense_lexical_match["ambiguity_matches"]:
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": "The transcript contains a competing emergency mechanism.",
            "reason_code": "mechanism_ambiguity",
        }
    if dense_lexical_match and not dense_lexical_match["required_satisfied"]:
        return {
            "confidence": "weak",
            "should_generate": False,
            "reason": "Required SOP trigger evidence is missing.",
            "reason_code": "required_signal_missing",
        }

    if lexical_top_id == dense_top_id:
        confidence = "strong" if distance <= STRONG_DISTANCE_THRESHOLD else "acceptable"
        return {
            "confidence": confidence,
            "should_generate": True,
            "reason": (
                f"Dense and trigger retrieval agree on {dense_top_id}; "
                f"distance={distance:.4f}, margin={margin!r}."
            ),
            "reason_code": "source_agreement",
        }

    if not lexical_matches and distance <= STRONG_DISTANCE_THRESHOLD:
        return {
            "confidence": "acceptable",
            "should_generate": True,
            "reason": (
                f"No trigger phrase matched, but dense retrieval is strong and separated; "
                f"distance={distance:.4f}, margin={margin!r}."
            ),
            "reason_code": "strong_dense_only",
        }

    return {
        "confidence": "weak",
        "should_generate": False,
        "reason": "The hybrid signals are insufficient to lock an SOP.",
        "reason_code": "insufficient_hybrid_signal",
    }
