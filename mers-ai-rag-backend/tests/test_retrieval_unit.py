import pytest

import hybrid_retriever
from hybrid_retriever import (
    classify_hybrid_confidence,
    retrieve_sop_bundle_hybrid,
)
from ingest_skill_cards import load_skill_cards
from skill_cards import load_incident_skill_cards, normalize_retrieval_query


EXPECTED_SOP_ID = "MED-CARDIAC-ARREST-001"
MED_001_QUERIES = (
    "My father collapsed and he is not breathing.",
    "My father collapsed and he is not briefing.",
    "He is unconscious and only gasping.",
    "She suddenly collapsed and is not breathing normally.",
    "My dad will not wake up and has stopped breathing.",
    "An adult is unresponsive with no normal breathing.",
    "We started CPR because he is not breathing.",
    "He fell down, will not respond, and his chest is not moving.",
)


def _dense_results(query: str, k: int = 5, request_id: str | None = None) -> list[dict]:
    del query, k, request_id
    return [
        {
            "rank": 1,
            "distance_score": 0.20,
            "sop_id": EXPECTED_SOP_ID,
            "skill_name": "Adult Cardiac Arrest / Not Breathing",
            "emergency_type": "medical",
            "priority_level": "P1",
            "full_sop_ref": "MED-001-CARDIAC-ARREST.md",
            "summary": "Adult collapsed and not breathing normally.",
        },
        {
            "rank": 2,
            "distance_score": 0.40,
            "sop_id": "MED-002-BREATHING-DIFFICULTY",
            "skill_name": "Severe Breathing Difficulty",
            "emergency_type": "medical",
            "priority_level": "P2",
            "full_sop_ref": "MED-002-BREATHING-DIFFICULTY.md",
            "summary": "Patient is awake but struggling to breathe.",
        },
    ]


def test_incident_collection_contains_exactly_23_cards():
    cards = load_incident_skill_cards()
    ids = {card["sop_id"] for card in cards}

    assert len(cards) == 23
    assert EXPECTED_SOP_ID in ids
    assert "CALL-001-SILENT-OPEN-LINE" not in ids
    assert "CALL-002-CHILD-CALLER" not in ids
    assert "OPS-001-PRANK-ABUSIVE-CALL" not in ids
    assert not any(sop_id.startswith(("SOP-", "RAG-", "QA-")) for sop_id in ids)


def test_ingestion_embeds_name_summary_and_reviewed_phrases():
    documents = load_skill_cards()
    cardiac = next(
        doc for doc in documents if doc.metadata["sop_id"] == EXPECTED_SOP_ID
    )

    assert len(documents) == 23
    assert "SOP: Adult Cardiac Arrest / Not Breathing" in cardiac.page_content
    assert "Summary:" in cardiac.page_content
    assert "not breathing normally" in cardiac.page_content


def test_normalization_preserves_raw_input_and_applies_reviewed_aliases():
    raw = "My father collapsed and he is not briefing."

    assert normalize_retrieval_query(raw) == "my father collapsed and he is not breathing"
    assert raw.endswith("briefing.")


@pytest.mark.parametrize("query", MED_001_QUERIES)
def test_curated_med_001_queries_pass_hybrid_gate(monkeypatch, query):
    monkeypatch.setattr(hybrid_retriever, "dense_retrieve", _dense_results)

    bundle = retrieve_sop_bundle_hybrid(query)
    confidence = classify_hybrid_confidence(bundle, query)

    assert bundle["best_match"]["sop_id"] == EXPECTED_SOP_ID
    assert bundle["lexical_top_id"] == EXPECTED_SOP_ID
    assert confidence["confidence"] in {"strong", "acceptable"}
    assert confidence["should_generate"] is True


def test_strong_dense_only_paraphrase_is_acceptable(monkeypatch):
    monkeypatch.setattr(hybrid_retriever, "dense_retrieve", _dense_results)
    query = "The person lies completely still and their condition suddenly changed."

    bundle = retrieve_sop_bundle_hybrid(query)
    confidence = classify_hybrid_confidence(bundle, query)

    assert bundle["lexical_matches"] == []
    assert confidence["confidence"] == "acceptable"
    assert confidence["reason_code"] == "strong_dense_only"


@pytest.mark.parametrize(
    ("query", "expected_sop"),
    (
        ("My father collapsed and is not breathing", "MED-CARDIAC-ARREST-001"),
        ("There is smoke and I am trapped in a room", "FIR-001-BUILDING-FIRE"),
        ("A car accident happened and fuel is leaking", "TRA-001-ROAD-TRAFFIC-COLLISION"),
    ),
)
def test_reviewed_lexical_paths_do_not_call_semantic_provider(
    monkeypatch, query, expected_sop
):
    def fail_dense(*args, **kwargs):
        raise AssertionError("reviewed lexical retrieval must not call Gemini")

    monkeypatch.setattr(hybrid_retriever, "dense_retrieve", fail_dense)

    bundle = retrieve_sop_bundle_hybrid(query)
    confidence = classify_hybrid_confidence(bundle, query)

    assert bundle["retrieval_path"] == "reviewed_lexical"
    assert bundle["best_match"]["sop_id"] == expected_sop
    assert confidence["should_generate"] is True
    assert confidence["reason_code"] == "reviewed_lexical_rule"
