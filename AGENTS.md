# AGENTS.md — Capstone Gaia Workspace

## Repo structure

Two independent projects at root level (not a monorepo):

- **`mers-ai-rag-backend/`** — FastAPI backend: 999 emergency dispatch voice agent + local hybrid SOP retrieval.
- **`mers-ai-platform/`** — Next.js dispatcher dashboard + caller voice UI.

They share no dependencies. Each has its own `package.json`, `node_modules`, lockfile.

---

## `mers-ai-rag-backend/`

### Runtime model (Phase 4)

- **Active calls are memory-only.** `voice/router.py` always builds `InMemoryIncidentRepository`; the Postgres runtime repository was removed. `ARCHIVE_DATABASE_URL` is the only DB the live process may touch (optional, terminal-only archive).
- **Local hybrid RAG, no pgVector at turn time.** Retrieval uses a committed embedding artifact `data/sop_skill_card_embeddings.v1.json` (23 SOPs, 3072-dim, SHA-256 validated) via `dense_retriever.py` + `hybrid_retriever.py`. Three reviewed lexical fast-paths (cardiac arrest, building fire, road collision) skip the Gemini embedding call; other queries use one Gemini embedding (cached per normalized query in `dense_retriever.embed_query_cached`) + local cosine search.
- **Half-duplex voice WebSocket.** `voice/agent_gateway.py` bridges browser audio ↔ AssemblyAI (STT) + Cartesia (TTS). Strict turn-taking via listening epochs and matched `playback_id`. No barge-in.
- **Optional terminal archive.** Dispatcher-authenticated `POST /dispatch/incidents/{id}/archive` writes a structured-only record to Supabase `public.incident_archives` via `persistence/archive.py`. No audio/partials/prompts/credentials are stored.

### Key entrypoints

```sh
source .venv/bin/activate
fastapi dev        # http://localhost:8000
```

- `main.py` — app, lifespan (loads local index, retention loop), `/health`, `/` (no `/dispatch/analyze` — that legacy endpoint was removed).
- `voice/router.py` — all `/voice/*` and `/dispatch/*` routes, repository/archive wiring, SSE event stream.
- `conversation/orchestrator.py` — async `ConversationOrchestrator`, the Main Voice Agent (no LangGraph/ReAct/ADK).
- Conversation intake order: caller name → raw location → callback. Deterministic extraction in `conversation/intake_extraction.py`; raw location persisted unmodified and marked caller-reported/unverified.
- `conversation/retrieval.py` → `hybrid_retriever.py` → `dense_retriever.py` → committed embeddings.
- `policies/` — typed EN/MS dispatch policies (3 detailed: cardiac, building fire, road collision).

### Tests

```sh
source .venv/bin/activate
pytest -q
```

### Environment

Requires `.env` with `GEMINI_API_KEY` and Supabase JWT verifier config. `VOICE_PERSISTENCE` must be `memory` (enforced in `voice/config.py`). Optional `ARCHIVE_DATABASE_URL` enables the terminal archive.

---

## `mers-ai-platform/`

### `mers-ai-platform/` — Next.js App Router

```sh
npm run dev      # port 3000
npm run lint     # eslint
```

- Dispatcher dashboard under `src/app/` + `src/components/dashboard/`; caller voice UI in `src/components/voice/` and `src/hooks/useVoiceSession.ts`.
- Server-side BFF helpers: `src/lib/rag-api.ts` (base URL + response pass-through), `src/lib/dispatcher-api.ts` (Supabase JWT + dispatcher role), `src/lib/call-api.ts` (caller token cookies).
- Live incident stream via SSE in `src/hooks/useDispatchStream.ts`; archive UI states in `src/components/dashboard/IntelligencePanel.tsx`.
- `.env.local` may define `NEXT_PUBLIC_RAG_API_URL` (defaults to `http://127.0.0.1:8000`). Supabase auth config in `src/lib/supabase/`.

### Tests / checks

```sh
npx tsc --noEmit
npm run lint
```

---

## OpenCode skills

`ragdemo/` has Matt Pocock engineering skills configured in `.agents/skills/` (pin `skills-lock.json`).
