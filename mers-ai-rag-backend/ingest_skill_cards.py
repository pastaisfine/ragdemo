import hashlib
import json
import math
import os
from datetime import UTC, datetime

from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from skill_cards import (
    DOCUMENT_TASK_TYPE,
    EMBEDDING_ARTIFACT_PATH,
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    QUERY_TASK_TYPE,
    build_embedding_text,
    canonical_json_bytes,
    embedding_source_sha256,
    load_incident_skill_cards,
)


load_dotenv()

def load_skill_cards() -> list[Document]:
    documents = []
    for card in load_incident_skill_cards():
        metadata = {
            "sop_id": card["sop_id"],
            "skill_name": card["skill_name"],
            "summary": card["summary"],
            "high_signal_phrases": card["high_signal_phrases"],
            "supporting_phrases": card["supporting_phrases"],
            "required_any": card["required_any"],
            "ambiguity_phrases": card["ambiguity_phrases"],
            "emergency_type": card["emergency_type"],
            "priority_level": card["priority_level"],
            "full_sop_ref": card["full_sop_ref"],
            "retrieval_role": "incident",
        }
        documents.append(
            Document(page_content=build_embedding_text(card), metadata=metadata)
        )

    return documents


def _normalized(vector: list[float]) -> list[float]:
    if len(vector) != EMBEDDING_DIMENSIONS or not all(math.isfinite(v) for v in vector):
        raise ValueError("Gemini returned an invalid SOP embedding")
    norm = math.sqrt(math.fsum(value * value for value in vector))
    if norm <= 0:
        raise ValueError("Gemini returned a zero-norm SOP embedding")
    return [value / norm for value in vector]


def main():
    google_api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not google_api_key:
        raise ValueError("GOOGLE_API_KEY or GEMINI_API_KEY is missing from .env")

    print("Loading skill cards...")
    documents = load_skill_cards()
    print(f"Loaded {len(documents)} incident skill cards.")

    print("Initializing Gemini embeddings...")
    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        api_key=google_api_key,
    )

    print("Generating immutable local SOP embeddings...")
    vectors = embeddings.embed_documents(
        [document.page_content for document in documents],
        task_type=DOCUMENT_TASK_TYPE,
    )
    artifact = {
        "schema": "mers-ai-sop-embeddings",
        "schema_version": 1,
        "embedding_text_version": 1,
        "model": EMBEDDING_MODEL,
        "document_task_type": DOCUMENT_TASK_TYPE,
        "query_task_type": QUERY_TASK_TYPE,
        "dimensions": EMBEDDING_DIMENSIONS,
        "normalized": True,
        "source_sha256": embedding_source_sha256(),
        "generated_at": datetime.now(UTC).isoformat(),
        "vectors": [
            {
                "sop_id": document.metadata["sop_id"],
                "embedding": _normalized(vector),
            }
            for document, vector in zip(documents, vectors, strict=True)
        ],
    }
    artifact["payload_sha256"] = hashlib.sha256(
        canonical_json_bytes(artifact)
    ).hexdigest()
    temporary = EMBEDDING_ARTIFACT_PATH.with_suffix(".tmp")
    temporary.write_bytes(canonical_json_bytes(artifact) + b"\n")
    temporary.replace(EMBEDDING_ARTIFACT_PATH)

    print(
        f"Done. Wrote {len(vectors)} local SOP embeddings to "
        f"{EMBEDDING_ARTIFACT_PATH.name}."
    )


if __name__ == "__main__":
    main()
