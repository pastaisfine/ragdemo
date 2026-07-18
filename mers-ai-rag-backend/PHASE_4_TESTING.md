# Phase 4 Main Voice Agent Verification

Phase 4 adds the asynchronous Main Voice Agent, multi-turn half-duplex audio,
typed English/Malay policies, an in-memory live incident feed, optional
dispatcher-triggered structured archives, dispatcher authentication, and the
authenticated operations dashboard.

The public caller route is a training simulation. It does not connect to a real
CAD or dispatch service.

## 1. Backend Configuration

Copy `.env.example` to `.env` and configure real values:

```env
# Optional post-call archive; never used by an active call.
ARCHIVE_DATABASE_URL=postgresql://postgres.PROJECT_REF:URL_ENCODED_PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
GEMINI_API_KEY=<rotated-gemini-key>
GEMINI_CHAT_MODEL=gemini-3.5-flash

VOICE_PERSISTENCE=memory
MAX_ACTIVE_CALLS=5
VOICE_CONNECTION_DEADLINE_SECONDS=30
VOICE_CALL_CREDENTIAL_SECONDS=3600
VOICE_AUDIO_TICKET_SECONDS=30
VOICE_RETENTION_POLL_SECONDS=300
VOICE_AUDIO_CACHE_DIR=.voice_cache
WEB_CONCURRENCY=1

SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_JWT_ISSUER=https://YOUR_PROJECT_REF.supabase.co/auth/v1
SUPABASE_JWT_AUDIENCE=authenticated

FRONTEND_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

ASSEMBLYAI_API_KEY=<rotated-assemblyai-key>
ASSEMBLYAI_SPEECH_MODEL=universal-3-5-pro
CARTESIA_API_KEY=<rotated-cartesia-key>
CARTESIA_VOICE_ID=<selected-english-malay-capable-voice-id>
CARTESIA_MODEL_ID=sonic-3.5
CARTESIA_API_VERSION=2026-03-01
```

Use only rotated credentials. Never put provider, database, service-role, or
Gemini secrets in `NEXT_PUBLIC_*` variables.

For local networks without IPv6 routing, Supabase's direct `db.PROJECT_REF`
endpoint times out. Copy the Session pooler URI from the project's Connect
dialog and URL-encode any special characters in the database password.

The live runtime is intentionally memory-only and does not survive backend
restart. This is an accepted single-worker demo constraint. Supabase is used
only when a dispatcher explicitly archives a terminal incident.

## 2. Supabase Migration

Apply this migration to enable the optional structured archive:

```text
supabase/migrations/20260717010000_terminal_incident_archives.sql
```

Use either the Supabase CLI:

```sh
supabase link --project-ref YOUR_PROJECT_REF
supabase db push
```

Or paste the migration into the Supabase SQL editor once. The migration creates
one immutable structured archive table and stores no transcripts or audio.

## 3. Dispatcher Account

Disable public sign-up in Supabase Auth. Create or invite dispatcher accounts
through Supabase administration, then assign the protected dispatcher role:

```sql
update auth.users
set raw_app_meta_data = coalesce(raw_app_meta_data, '{}'::jsonb)
  || '{"roles":["dispatcher"]}'::jsonb
where email = 'dispatcher@example.com';
```

The frontend has `/login`, `/set-password`, invite confirmation, and logout.
There is intentionally no public sign-up page.

## 4. Frontend Configuration

Create `mers-ai-platform/.env.local`:

```env
RAG_API_URL=http://127.0.0.1:8000
VOICE_PUBLIC_WS_URL=ws://127.0.0.1:8000
NEXT_PUBLIC_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<supabase-anon-key>
```

For hosted HTTPS deployment, `VOICE_PUBLIC_WS_URL` must use a browser-reachable
`wss://` endpoint. It must not be an internal container hostname.

## 5. Deterministic Verification

From `mers-ai-rag-backend` on Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m compileall main.py auth conversation persistence policies voice tests
.\.venv\Scripts\python.exe -m pytest -q
```

From `mers-ai-platform`:

```powershell
npx tsc --noEmit
npm run build
```

The deterministic suite verifies:

- Name, raw location, callback intake order and retry behavior.
- Raw location preservation without homophone correction.
- Exactly-once background retrieval and one weak clarification retry.
- All 23 incident SOP mappings and three detailed typed policies.
- Cardiac affirmative responses do not enter CPR.
- Fire and road immediate-safety preemption followed by intake.
- English/Malay immutable template coverage and speech guardrails.
- No unqualified real-dispatch claims.
- Matching playback IDs and strict half-duplex listening epochs.
- Duplicate provider finals cannot cross into another caller turn.
- Scoped call credentials and one-use WebSocket tickets.
- Dispatcher JWT role checks and Stop Agent behavior.
- In-memory repository idempotency, immutable SOP locks, event replay, and 24-hour expiry.
- Local embedding artifact validation and database-free semantic retrieval.
- Terminal-only idempotent structured archive behavior.
- Static audio cache persistence, invalidation, atomic writes, and dynamic-text exclusion.

## 6. Optional Static Audio Prewarm

With Cartesia credentials configured:

```powershell
.\.venv\Scripts\python.exe prewarm_voice_cache.py
```

This generates only immutable, non-personal English/Malay templates. It never
caches caller audio, caller fields, transcript-derived speech, or dynamic
terminal assignment text.

Delete `.voice_cache` whenever the selected voice or output configuration is
changed outside the configured cache key. Template version changes invalidate
entries automatically.

## 7. Start Services

Backend:

```powershell
cd mers-ai-rag-backend
.\.venv\Scripts\Activate.ps1
fastapi dev main.py --host 127.0.0.1 --port 8000
```

Frontend, in a second terminal:

```powershell
cd mers-ai-platform
npm run dev
```

Open:

```text
Caller:     http://localhost:3000/voice
Dispatcher: http://localhost:3000/login
```

## 8. Manual Cardiac Scenario

1. Accept the simulation disclosure and select English.
2. Start the simulation and grant microphone permission.
3. Confirm the training-qualified greeting finishes before listening begins.
4. Say: `My father collapsed and is not breathing.`
5. Give a fictional name when asked.
6. Give a fictional raw location. Confirm the dashboard preserves the exact STT text.
7. Give a fictional callback number.
8. Follow the speakerphone, position, hand-placement, and compression prompts.
9. Confirm that saying the person is responsive or breathing normally prevents CPR steps.
10. Confirm the final response says an ambulance would be assigned *in this simulation*.
11. Confirm the microphone closes at the policy terminal state.

## 9. Manual Fire And Road Scenarios

Building fire:

```text
There is smoke everywhere and I am trapped in a room.
```

Confirm the trapped branch plays before unfinished intake, then name, location,
and callback collection resumes.

Road collision:

```text
There was a crash and fuel is leaking onto the road.
```

Confirm the fuel-safety branch plays before unfinished intake, then intake
resumes. Phase 4 intentionally does not transition either incident into a
secondary cardiac policy.

## 10. Dashboard Verification

1. Sign in with an invited user carrying `app_metadata.roles=["dispatcher"]`.
2. Confirm anonymous users cannot open dashboard data or SSE.
3. Confirm only finalized caller and agent turns appear.
4. Confirm caller name, raw unverified location, callback, SOP, actions, and retrieval attempts appear.
5. Confirm no fake map coordinate is shown for raw location text.
6. Select Stop Agent while listening, processing, and speaking in separate runs.
7. Confirm Stop Agent is idempotent and closes the caller channel.
8. Confirm terminal incidents show `Save to Supabase` and active incidents do not.
9. Save once, then confirm the button reports `Saved to Supabase`.
10. Confirm the archive row contains only structured fields and expires 24 hours after call creation.
11. Restarting FastAPI before saving should remove the unsaved incident; this is expected for the demo.

## 11. Live Acceptance

Run with rotated provider credentials and fictional caller data only:

- Exercise canonical retrieval for all 23 indexed SOPs.
- Run cardiac, building-fire, and road-collision flows in English and Malay.
- Measure five cold and five warm template turns; warm P95 final-STT-to-first-audio must be below 1.5 seconds.
- Measure five Gemini-assisted extraction turns; P95 final-STT-to-first-audio must be below 3.5 seconds.
- Disconnect during provider connect, retrieval, TTS, and drain wait; cleanup must finish within three seconds.
- Create a session without opening its socket; it must release capacity after the configured connection deadline.
- Verify a consumed audio ticket cannot be replayed.
- Verify two browser tabs cannot overwrite each other's incident-scoped call credentials.

Provider, Supabase migration, JWT, and latency checks are intentionally not part
of the default test suite because they require external services and billable
credentials.
