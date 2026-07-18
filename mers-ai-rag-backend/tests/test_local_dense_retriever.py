import math

import dense_retriever
from skill_cards import EMBEDDING_DIMENSIONS, load_incident_skill_cards


def test_committed_local_index_matches_all_incident_cards():
    index = dense_retriever.load_local_index()

    assert len(index) == 23
    assert {sop_id for sop_id, _ in index} == {
        card["sop_id"] for card in load_incident_skill_cards()
    }
    assert all(len(vector) == EMBEDDING_DIMENSIONS for _, vector in index)
    assert all(
        math.isclose(math.fsum(value * value for value in vector), 1.0, abs_tol=1e-5)
        for _, vector in index
    )


def test_local_cosine_search_is_deterministic(monkeypatch):
    first = (1.0,) + (0.0,) * (EMBEDDING_DIMENSIONS - 1)
    second = (0.0, 1.0) + (0.0,) * (EMBEDDING_DIMENSIONS - 2)
    monkeypatch.setattr(
        dense_retriever,
        "load_local_index",
        lambda: (("SOP-B", second), ("SOP-A", first)),
    )

    ranked = dense_retriever._local_vector_search(list(first), 2)

    assert ranked[0] == ("SOP-A", 0.0)
    assert ranked[1] == ("SOP-B", 1.0)


def test_dense_retriever_has_no_database_dependency():
    source_names = set(dense_retriever.__dict__)

    assert "PGVector" not in source_names
    assert "DATABASE_URL" not in source_names
