# Session Changes

## Current Architecture

- Active calls are memory-only (`InMemoryIncidentRepository`); the Postgres runtime repository was removed.
- Retrieval is a local hybrid index (`data/sop_skill_card_embeddings.v1.json`) via `dense_retriever.py` + `hybrid_retriever.py`. Three reviewed lexical fast-paths (cardiac arrest, building fire, road collision) skip the Gemini embedding call; other queries use one Gemini embedding (cached per normalized query) plus local cosine search.
- The half-duplex voice WebSocket (`voice/agent_gateway.py`) bridges browser audio to AssemblyAI (STT) and Cartesia (TTS).
- The optional terminal archive (`POST /dispatch/incidents/{id}/archive`) writes a structured-only record to Supabase `public.incident_archives`. No audio, partials, prompts, or credentials are stored.
- The legacy `POST /dispatch/analyze` transcript endpoint and `rag_pipeline.py` were removed.

## Local Services

```sh
# RAG backend (voice agent + local hybrid RAG), port 8000
cd mers-ai-rag-backend
fastapi dev
```

```sh
# Dispatcher dashboard + caller voice UI, port 3000
cd mers-ai-platform
npm run dev
```

## Validation

- Backend: `source .venv/bin/activate && pytest -q`
- Frontend: `npm run lint` and `npx tsc --noEmit`
