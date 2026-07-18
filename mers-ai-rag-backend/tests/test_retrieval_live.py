import math
import os
from time import perf_counter

import pytest

from hybrid_retriever import (
    classify_hybrid_confidence,
    retrieve_sop_bundle_hybrid,
)
from tests.test_retrieval_unit import EXPECTED_SOP_ID, MED_001_QUERIES


pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("RUN_LIVE_RAG_TESTS") != "1",
        reason="Set RUN_LIVE_RAG_TESTS=1 to use Gemini and Supabase.",
    ),
]


def _retrieve(query: str):
    started_at = perf_counter()
    bundle = retrieve_sop_bundle_hybrid(query, k=5)
    elapsed_ms = (perf_counter() - started_at) * 1000
    confidence = classify_hybrid_confidence(bundle, query)
    return bundle, confidence, elapsed_ms


def test_live_med_001_top_1_acceptance():
    results = []
    for query in MED_001_QUERIES:
        bundle, confidence, elapsed_ms = _retrieve(query)
        results.append(
            (
                query,
                bundle["best_match"]["sop_id"] if bundle["best_match"] else None,
                confidence["confidence"],
                confidence["reason_code"],
                round(elapsed_ms, 2),
            )
        )

    for result in results:
        print(result)
    assert all(result[1] == EXPECTED_SOP_ID for result in results)
    assert all(result[2] in {"strong", "acceptable"} for result in results)


def test_live_warm_p95_is_under_1500_ms():
    _retrieve(MED_001_QUERIES[0])
    durations = []
    for _ in range(5):
        for query in MED_001_QUERIES:
            _, _, elapsed_ms = _retrieve(query)
            durations.append(elapsed_ms)

    ordered = sorted(durations)
    p95 = ordered[math.ceil(len(ordered) * 0.95) - 1]
    print(
        {
            "runs": len(durations),
            "min_ms": round(ordered[0], 2),
            "median_ms": round(ordered[len(ordered) // 2], 2),
            "p95_ms": round(p95, 2),
            "max_ms": round(ordered[-1], 2),
        }
    )
    assert p95 < 1500, f"Warm retrieval P95 was {p95:.2f} ms"
