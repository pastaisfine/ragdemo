# Deployment Constraints

Active calls must use `VOICE_PERSISTENCE=memory`. PostgreSQL is deliberately
excluded from session creation, tickets, turns, retrieval, and dashboard SSE.
An unsaved incident is lost if the single FastAPI process restarts.

Set `ARCHIVE_DATABASE_URL` only for the dispatcher-triggered terminal archive.
Apply `supabase/migrations/20260717010000_terminal_incident_archives.sql`,
configure Supabase JWT issuer/audience, and assign invited dashboard users the
protected `dispatcher` app-metadata role.

Runtime SOP retrieval uses the validated local artifact under `data/`; it does
not query pgVector. Regenerate it explicitly with `python ingest_skill_cards.py`
after reviewed skill-card embedding text changes.

Run exactly one FastAPI worker by setting `WEB_CONCURRENCY=1`. Active conversation
and WebSocket ownership is process-local; startup rejects multiple workers until a
distributed ownership design is implemented. This service does not rehydrate active
orchestrators across process restarts.

The frontend must use a browser-reachable `wss://` value for
`VOICE_PUBLIC_WS_URL` in HTTPS deployments. Provider credentials remain backend
only. Static non-personal speech can be prewarmed with
`python prewarm_voice_cache.py` and persisted under `VOICE_AUDIO_CACHE_DIR`.
