import asyncio
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

class RetrievalResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    query: str
    strong: bool
    confidence: str
    reason: str
    reason_code: str
    sop_id: str | None = None


@runtime_checkable
class RetrievalService(Protocol):
    async def retrieve(self, query: str, *, request_id: str) -> RetrievalResult: ...


class HybridRetrievalService:
    """Typed async boundary around the existing synchronous hybrid retriever."""

    def __init__(self, *, match_count: int = 5) -> None:
        self._match_count = match_count

    async def retrieve(self, query: str, *, request_id: str) -> RetrievalResult:
        return await asyncio.to_thread(self._retrieve, query, request_id)

    def _retrieve(self, query: str, request_id: str) -> RetrievalResult:
        from hybrid_retriever import (
            classify_hybrid_confidence,
            retrieve_sop_bundle_hybrid,
        )

        bundle = retrieve_sop_bundle_hybrid(
            query, k=self._match_count, request_id=request_id
        )
        decision = classify_hybrid_confidence(bundle, query)
        best_match: dict[str, Any] | None = bundle.get("best_match")
        sop_id = best_match.get("sop_id") if best_match else None
        strong = bool(decision.get("should_generate") and sop_id)
        return RetrievalResult(
            query=query,
            strong=strong,
            confidence=str(decision.get("confidence", "weak")),
            reason=str(decision.get("reason", "No retrieval decision was returned.")),
            reason_code=str(decision.get("reason_code", "unknown")),
            sop_id=sop_id if strong else None,
        )
