# MERS-AI System Architecture

This document describes the active architecture of the MERS-AI emergency-call
training platform. It covers the Next.js caller and dispatcher application, the
FastAPI voice and retrieval backend, their protocols, data flows, security
boundaries, persistence model, external providers, and operational constraints.

The caller experience is a training simulation. The system does not connect to
a real computer-aided dispatch (CAD), ambulance, police, or fire dispatch
service, and it must not claim that real responders have been assigned.

## 1. System Overview

The workspace contains two independently installed and deployed applications:

| Project | Stack | Responsibility |
| --- | --- | --- |
| `mers-ai-platform/` | Next.js 15, React 19, TypeScript, Supabase SSR, Mapbox GL | Public caller voice UI, authenticated dispatcher dashboard, and backend-for-frontend routes |
| `mers-ai-rag-backend/` | FastAPI, Python, WebSockets, Gemini, AssemblyAI, Cartesia | Live call state, conversation orchestration, speech integration, SOP retrieval, location resolution, dispatcher APIs, and optional terminal archives |

They do not share dependencies or a generated client package. Their HTTP,
WebSocket, SSE, and data contracts are maintained manually between:

- `mers-ai-rag-backend/voice/models.py`
- `mers-ai-platform/src/types/voice.ts`

The high-level topology is:

```text
Caller browser
  |-- HTTPS --> Next.js /api/voice/* --> FastAPI /voice/*
  `-- WSS directly ------------------> FastAPI voice WebSocket
                                             |-- AssemblyAI streaming STT
                                             |-- Cartesia streaming TTS
                                             |-- Gemini extraction/retrieval
                                             `-- Mapbox location search

Dispatcher browser
  |-- HTTPS --> Supabase Auth
  |-- HTTPS --> Next.js /api/dispatch/* --> FastAPI /dispatch/*
  |-- SSE ----> Next.js BFF -------------> FastAPI event stream
  `-- HTTPS --> Mapbox GL map assets

FastAPI process
  |-- Live incidents, events, and credentials: process memory
  |-- SOP embeddings: committed local JSON artifact
  `-- Optional terminal archive: Supabase PostgreSQL
```

The central architectural constraint is that one FastAPI process owns all live
state. Supabase is used for dispatcher identity and an optional explicit
terminal archive, not for live incident persistence or turn-time vector search.

## 2. Repository Structure

```text
ragdemo/
|-- mers-ai-platform/                 Next.js application
|   |-- public/                       Browser AudioWorklets
|   `-- src/
|       |-- app/                      App Router pages and BFF routes
|       |-- components/               Shared, dashboard, auth, and voice UI
|       |-- hooks/                    Voice and dispatcher state machines
|       |-- lib/                      API, security, and Supabase helpers
|       |-- types/                    Frontend transport/domain types
|       `-- views/                    Dashboard, reports, documentation
|
`-- mers-ai-rag-backend/              FastAPI application
    |-- auth/                          Supabase JWT verification
    |-- conversation/                  Orchestration, intake, retrieval adapter
    |-- data/                          SOP cards, signals, vectors, full SOPs
    |-- location/                      Gemini/Mapbox location resolution
    |-- persistence/                   Memory repository and terminal archive
    |-- policies/                      Reviewed SOP conversation policies
    |-- supabase/migrations/           Archive and historical schemas
    |-- tests/                         Backend automated tests
    |-- voice/                         Routes, gateway, providers, audio cache
    |-- dense_retriever.py             Local vector index and cosine search
    |-- hybrid_retriever.py            Lexical/dense retrieval and confidence
    `-- main.py                        FastAPI entrypoint and lifecycle
```

## 3. Frontend Architecture

### 3.1 Next.js route tree

The active frontend uses the App Router under `mers-ai-platform/src/app/`.
The `(platform)` route group does not appear in public URLs.

```text
/
|-- page.tsx                              Redirects to /dashboard
|-- layout.tsx                            Global HTML, metadata, and CSS
|-- login/page.tsx                        Dispatcher sign-in
|-- set-password/page.tsx                 Invited-user password setup
|-- voice/page.tsx                        Public caller simulation
|-- (platform)/
|   |-- layout.tsx                        Session and dispatcher-role guard
|   |-- dashboard/page.tsx                Live operations dashboard
|   |-- reports/page.tsx                  Static demonstration report
|   `-- documentation/page.tsx            Static product documentation
|-- auth/
|   |-- confirm/route.ts                  Invite/OTP callback
|   `-- signout/route.ts                  Session sign-out
`-- api/
    |-- voice/
    |   |-- readiness/route.ts
    |   `-- sessions/
    |       |-- route.ts
    |       `-- [incidentId]/
    |           |-- route.ts
    |           |-- end/route.ts
    |           `-- socket-ticket/route.ts
    `-- dispatch/
        |-- events/route.ts
        `-- incidents/
            |-- route.ts
            `-- [incidentId]/
                |-- route.ts
                |-- archive/route.ts
                |-- stop-agent/route.ts
                `-- locations/
                    |-- search/route.ts
                    `-- select/route.ts
```

The protected platform layout verifies the Supabase session and requires the
`dispatcher` role before rendering `/dashboard`, `/reports`, or
`/documentation`. The public `/voice` route intentionally sits outside that
layout.

Key files:

- `mers-ai-platform/src/app/layout.tsx`
- `mers-ai-platform/src/app/(platform)/layout.tsx`
- `mers-ai-platform/src/app/voice/page.tsx`
- `mers-ai-platform/src/components/Layout.tsx`

### 3.2 Backend-for-frontend layer

Next.js acts as a backend-for-frontend (BFF) for browser HTTP and SSE traffic.
The browser normally calls same-origin `/api/*` routes instead of FastAPI
directly. The voice WebSocket is the exception because binary audio travels
directly between the browser and FastAPI after ticket issuance.

Core helpers:

| File | Responsibility |
| --- | --- |
| `src/lib/rag-api.ts` | Resolves the server-only FastAPI base URL and streams upstream responses |
| `src/lib/dispatcher-api.ts` | Verifies the Supabase user and role, then forwards the access token |
| `src/lib/call-api.ts` | Reads incident-scoped caller cookies and forwards call credentials |
| `src/lib/request-security.ts` | Enforces same-origin JSON mutations |

The BFF provides:

- Same-origin browser endpoints.
- Server-side Supabase session access.
- Dispatcher role validation before requests reach FastAPI.
- HTTP-only storage for caller call tokens.
- Origin, `Sec-Fetch-Site`, and content-type checks for JSON mutations.
- Response streaming and proxy-buffering header pass-through for SSE.
- Construction of a browser-reachable `ws:` or `wss:` voice URL.

### 3.3 Caller token handling

FastAPI returns a call bearer token when it creates a session. The Next.js
session route removes that token from the browser-visible response and stores it
in an incident-specific cookie.

The cookie is:

- HTTP-only.
- `SameSite=Strict`.
- Secure in production.
- Scoped to `/api/voice`.
- Named from a SHA-256-derived incident identifier.

Subsequent session-status, end-session, and socket-ticket requests read the
cookie server-side and forward the credential to FastAPI as a bearer token.
Browser JavaScript never receives the reusable call token.

Implementation: `mers-ai-platform/src/lib/call-api.ts`.

### 3.4 Caller voice UI

The caller experience is implemented by:

- `mers-ai-platform/src/components/voice/VoiceConsole.tsx`
- `mers-ai-platform/src/hooks/useVoiceSession.ts`
- `mers-ai-platform/public/voice-capture-worklet.js`
- `mers-ai-platform/public/voice-playback-worklet.js`

The UI requires an explicit training disclosure, language selection, microphone
permission, backend readiness, session creation, and WebSocket connection.

The hook manages these phases:

```text
checking -> ready -> requesting -> connecting
         -> speaking -> listening -> processing
         -> speaking ... -> ending -> ended
```

It uses setup generations and `AbortController` instances to prevent stale
asynchronous setup from attaching resources after a cancellation or retry.
Cleanup closes microphone tracks, AudioWorklets, AudioContexts, the WebSocket,
and the backend session.

### 3.5 Dispatcher dashboard

The dashboard is composed in `mers-ai-platform/src/views/Dashboard.tsx` and has
three operational areas:

- An incident queue.
- A map and dispatcher location-correction panel.
- An intelligence panel showing turns, actions, retrieval, SOP, and status.

`mers-ai-platform/src/hooks/useDispatchStream.ts` owns the dashboard state:

- Incident summaries.
- Selected incident ID and detail.
- SSE connection status.
- Stop-agent state.
- Per-incident archive state.
- Request-generation counters that reject stale responses.

At startup it loads the incident list and opens the SSE stream. Selecting an
incident loads its current detail. SSE events are treated as invalidations, not
as complete state patches: the hook refetches the incident list and affected
detail from the normal GET endpoints.

The stream parser uses `fetch` rather than native `EventSource`, stores its
cursor in `sessionStorage`, deduplicates event IDs, and reconnects with bounded
exponential backoff.

## 4. FastAPI Composition and Lifecycle

The backend entrypoint is `mers-ai-rag-backend/main.py`.

At startup it:

1. Loads and validates the committed local embedding artifact.
2. Starts the in-memory incident-retention loop.
3. Serves the voice, dispatcher, health, WebSocket, and SSE routes.

At shutdown it:

1. Cancels the retention loop.
2. Signals active voice sockets to stop.
3. Closes the conversation registry and remaining orchestrators.

The process-global dependency graph is built in
`mers-ai-rag-backend/voice/router.py`:

```text
VoiceRuntimeConfig.from_env()
  |-- InMemoryIncidentRepository
  |-- Optional PsycopgIncidentArchiveRepository
  |-- HybridRetrievalService
  |-- ConversationRegistry
  |   |-- GeminiIntakeExtractionService
  |   `-- Optional LocationAgent
  `-- AgentVoiceGateway
      `-- Process-wide AudioCache
```

FastAPI dependency accessors expose these globals so tests can replace them.

Major backend boundaries:

| Module | Responsibility |
| --- | --- |
| `main.py` | Application setup, lifecycle, CORS, health |
| `voice/router.py` | REST, WebSocket, dispatcher, and SSE APIs |
| `voice/agent_gateway.py` | Active browser/STT/TTS voice bridge |
| `voice/providers/` | AssemblyAI and Cartesia adapters |
| `conversation/orchestrator.py` | Serialized conversation state machine |
| `conversation/registry.py` | Per-incident orchestrator ownership and capacity |
| `conversation/intake.py` | Ordered caller intake and retries |
| `conversation/intake_extraction.py` | Deterministic and Gemini extraction |
| `conversation/retrieval.py` | Async boundary over synchronous hybrid retrieval |
| `policies/` | Reviewed SOP-to-agency and conversation-policy mappings |
| `location/agent.py` | Location normalization, search, scoring, and confirmation |
| `persistence/memory.py` | Live incidents, turns, actions, events, and credentials |
| `persistence/archive.py` | Optional immutable terminal archive |
| `auth/` | Supabase JWT/JWKS verification |

## 5. API Surface

### 5.1 Public and caller routes

| Method and route | Authentication | Purpose |
| --- | --- | --- |
| `GET /` | None | Service status |
| `GET /health` | None | Configuration summary |
| `GET /voice/readiness` | None | Provider and repository readiness |
| `POST /voice/sessions` | None | Create an incident, orchestrator, and call credential |
| `GET /voice/sessions/{id}` | Call bearer | Read caller-visible session status |
| `POST /voice/sessions/{id}/socket-ticket` | Call bearer | Issue a short-lived one-use audio ticket |
| `POST /voice/sessions/{id}/end` | Call bearer | End the caller session |
| `WS /voice/sessions/{id}/audio` | Origin and audio ticket | Run the voice stream |

Session creation requires accepted training consent and an `en` or `ms`
language value. The registry rejects creation above the configured active-call
limit with HTTP 429. An unconnected session is automatically closed after the
connection deadline.

### 5.2 Dispatcher routes

Every dispatcher route requires a verified Supabase JWT with `dispatcher` in
`app_metadata.roles`.

| Method and route | Purpose |
| --- | --- |
| `GET /dispatch/incidents` | List retained incidents |
| `GET /dispatch/incidents/{id}` | Return incident, final turns, actions, and retrieval attempts |
| `GET /dispatch/events` | Stream replayable process-local SSE events |
| `POST /dispatch/incidents/{id}/stop-agent` | Idempotently kill an active agent |
| `GET /dispatch/incidents/{id}/locations/search` | Search Mapbox candidates |
| `POST /dispatch/incidents/{id}/locations/select` | Confirm an audited dispatcher location |
| `POST /dispatch/incidents/{id}/archive` | Archive an unexpired terminal incident |

There is no active `/dispatch/analyze` endpoint and no transcript-injection API.

## 6. Caller Session Lifecycle

### 6.1 Session creation

```text
Caller accepts disclosure
  -> browser requests microphone access
  -> POST Next.js /api/voice/sessions
  -> BFF validates same-origin JSON and consent
  -> POST FastAPI /voice/sessions
  -> registry creates incident and orchestrator
  -> orchestrator queues the greeting
  -> repository issues call credential
  -> BFF stores call token in HTTP-only cookie
  -> browser receives incident ID and status
```

Each incident receives a 24-hour retention deadline. The registry owns its live
orchestrator until the conversation becomes terminal, the connection deadline
expires, or the process shuts down.

### 6.2 Socket-ticket exchange

The browser asks the BFF for a socket ticket. The BFF authenticates with the
HTTP-only call cookie, FastAPI issues a short-lived `audio` credential, and the
BFF returns a complete browser-reachable WebSocket URL.

The audio ticket is:

- Randomly generated.
- Stored only as a SHA-256 digest.
- Bound to one incident and the `audio` scope.
- Short-lived.
- Atomically consumed at connection time.
- Invalid after first use.

FastAPI also checks the exact WebSocket `Origin` and allows only one connected
socket per incident.

### 6.3 Termination

A call can terminate because of:

- Completion of the selected policy.
- Caller end request.
- Dispatcher stop-agent request.
- Browser disconnect.
- Provider failure.
- Maximum call duration.
- Application shutdown.

Terminal transition revokes all incident credentials, cancels pending speech
actions, closes provider connections, releases registry capacity, and emits
incident events.

## 7. Voice WebSocket Protocol

The active gateway is `mers-ai-rag-backend/voice/agent_gateway.py`. It enforces
strict half-duplex operation with no barge-in:

```text
CONNECTING
  -> SPEAKING
  -> WAITING_FOR_DRAIN
  -> LISTENING
  -> PROCESSING
  -> SPEAKING
  -> ...
  -> ENDED
```

Caller audio outside `LISTENING` is discarded.

### 7.1 Gateway task model

For each connection the gateway creates:

- One bounded outbound frame queue.
- One sole WebSocket writer task.
- One browser receive task.
- One provider connection task.
- One AssemblyAI receive task.
- One orchestrator command task.
- One maximum-call timer.
- One application-shutdown watcher.

All WebSocket writes pass through the sole writer, preventing concurrent writes
and applying bounded backpressure.

### 7.2 Server control messages

The server sends JSON control messages including:

- `voice.connecting`
- `voice.connected`
- `stt.connected`
- `tts.started`
- `tts.ended`
- `voice.listening`
- `voice.processing`
- `session.ended`
- `voice.error`
- `pong`

Normal control messages do not contain transcript or spoken text.

The browser can send:

- `ping`
- `playback.drained`
- `caller.stop`

### 7.3 Browser-to-server audio

The capture AudioWorklet obtains microphone samples, resamples them to 16 kHz,
converts them to signed 16-bit little-endian PCM, and emits approximately 100 ms
chunks.

Each WebSocket binary frame begins with this 12-byte header:

```text
Bytes 0..3    ASCII "MERS"
Bytes 4..7    Listening epoch, unsigned 32-bit big-endian
Bytes 8..11   Sequence number, unsigned 32-bit big-endian
Bytes 12..N   PCM s16le payload
```

FastAPI accepts the frame only when:

- The gateway is listening.
- The epoch matches the current `Listen` command.
- The sequence is newer than the last accepted sequence.
- The frame is within the configured size limit.

Epochs prevent delayed audio from an earlier caller turn from entering a later
turn. Sequence numbers reject duplicate and reordered frames.

### 7.4 STT handling

AssemblyAI receives accepted PCM. The gateway retains at most the three latest
distinct partial hypotheses in memory. It does not persist partials or forward
transcript text to the caller browser.

Only a finalized result received during the active listening epoch is submitted
to the orchestrator. Provider turn IDs are deduplicated across the connection.
The retained partials may be supplied as evidence to location normalization and
are then discarded.

### 7.5 Server-to-browser audio

For each `Speak` command, FastAPI:

1. Sends `tts.started` with an incident-scoped playback ID.
2. Streams cached or newly synthesized Cartesia PCM.
3. Sends `tts.ended` with the same playback ID.
4. Waits for the browser's matching `playback.drained` acknowledgement.

The playback AudioWorklet reports drain only after all queued 24 kHz PCM has
actually been rendered. A stale or mismatched acknowledgement cannot advance
the conversation. The agent turn and completed speech action are persisted only
after the correct drain acknowledgement.

## 8. Conversation Orchestrator

Every active incident has one `ConversationOrchestrator` in
`mers-ai-rag-backend/conversation/orchestrator.py`.

The orchestrator owns all mutable call state. Public methods enqueue typed
events onto one `asyncio.Queue`, and one run loop processes them serially. This
prevents races among:

- Finalized STT.
- Playback acknowledgements.
- Retrieval completion.
- Location resolution.
- Dispatcher location changes.
- Caller or dispatcher termination.

Runtime states are `NEW`, `ACTIVE`, `CLOSED`, and `KILLED`. Retrieval has a
separate state model including idle, pending, strong, weak, failed, and timed
out states.

### 8.1 Main conversation flow

```text
Training-qualified greeting
  -> listen for emergency statement
  -> store emergency statement
  |-- start SOP retrieval asynchronously
  `-- ask caller name
      -> ask exact raw location
         |-- start location resolution asynchronously
         `-- ask callback number
             -> resolve location confirmation if needed
             -> wait for or clarify retrieval if needed
             -> execute the selected reviewed policy
             -> speak simulation-qualified terminal assignment
             -> close after playback drains
```

Retrieval and location work run in the background while deterministic intake
continues, reducing voice latency without allowing concurrent state mutation.

### 8.2 Input acceptance and idempotency

Final STT is accepted only while the runtime is active, caller input is enabled,
and the expected input category matches the current turn.

Final-turn IDs are idempotent:

- Same ID and same text is ignored as a duplicate.
- Same ID and different text is rejected as a conflict.
- Input arriving while speaking or processing is rejected.

### 8.3 Intake state machine

Caller intake order is fixed:

1. Caller name.
2. Exact caller-reported location.
3. Callback number.

Each field allows two attempts. Name may remain absent after retries, while
location and callback can block further progress. Accepted fields are stored as
caller-reported and unverified.

The raw location is preserved exactly as finalized by STT. Normalized,
geocoded, and manually selected values are stored separately so provenance is
never lost.

### 8.4 Intake extraction

`conversation/intake_extraction.py` provides two layers:

1. Deterministic extraction handles simple English/Malay name forms, numeric
   callback strings, and spoken digit words.
2. Gemini structured extraction runs only when deterministic name or callback
   extraction fails.

Exact location deliberately bypasses intake extraction and retains the original
finalized utterance.

### 8.5 Speech action lifecycle

Before speaking, the orchestrator renders a reviewed template, creates a
playback ID, reserves an auditable `speak` action, disables caller input, and
queues a `Speak` command.

After the matching browser drain, it completes the action, appends the final
agent turn, and advances the state machine. Pending actions are cancelled if
the incident terminates before playback completes.

## 9. Retrieval and RAG Architecture

The retrieval pipeline is local-first and hybrid:

```text
Emergency statement
  -> query normalization
  -> reviewed lexical retrieval
  -> reviewed lexical fast path, when eligible
  -> otherwise one Gemini query embedding
  -> local cosine scan over committed vectors
  -> lexical/dense confidence classification
  -> SOP ID
  -> reviewed conversation policy
```

There is no pgVector or database request in the active retrieval path.

### 9.1 Retrieval assets

The committed corpus consists of:

- `data/sop_skill_cards.jsonl`
- `data/retrieval_signals.json`
- `data/sop_skill_card_embeddings.v1.json`
- `data/full_sops/`

There are 23 reviewed incident skill cards and one 3,072-dimensional normalized
vector for each card.

### 9.2 Startup validation

`dense_retriever.load_local_index()` validates:

- Artifact and source checksums.
- Schema and embedding metadata.
- Model and task types.
- 3,072-dimensional vectors.
- Finite, nonzero, normalized values.
- Exactly one vector for every card.
- No duplicate SOP IDs.

Any mismatch fails application startup instead of allowing retrieval against an
unknown or stale index.

### 9.3 Lexical fast paths

Three reviewed situations can skip the Gemini query embedding:

- Cardiac arrest.
- Building fire.
- Road traffic collision.

The fast paths require reviewed lexical signals and ambiguity guards. Other
queries use one Gemini query embedding, cached by normalized query, followed by
an in-process cosine scan over the 23 vectors.

### 9.4 Confidence gate and retry

Hybrid confidence considers:

- Whether the statement contains actionable context.
- Reviewed lexical rule matches.
- Dense distance.
- The top-two distance margin.
- Lexical ties and competing mechanisms.
- Lexical/dense agreement.
- Required evidence.

Only a strong result may lock an SOP. A first weak result causes one
clarification after intake. The second retrieval combines the original
emergency statement with the clarification. A second weak result, timeout, or
provider failure takes a safe terminal failure path rather than generating
unreviewed instructions.

The SOP lock is immutable after selection.

### 9.5 Separation of retrieval and generation

Retrieval can load full SOP Markdown for verification and tooling, but the
active orchestrator does not pass that document to an open-ended generative
agent. It uses the selected SOP ID to load a reviewed typed policy and authored
speech templates.

This constrains Gemini's active responsibilities to query embedding and limited
structured extraction or normalization. Gemini does not freely compose the
emergency instructions delivered to the caller.

## 10. Policy and Speech Architecture

`mers-ai-rag-backend/policies/` maps all 23 retrievable SOP IDs to:

- One or more simulated agencies.
- An ordered sequence of reviewed actions or questions.
- Optional deterministic branches.

Detailed policy behavior exists for:

- Cardiac arrest.
- Building fire.
- Road collision.

The remaining SOPs use reviewed linear step sequences. The architecture does
not transition from one selected SOP into a secondary policy during the same
call.

Cardiac policy questions determine whether CPR instructions should continue.
Building-fire and road-collision branches can deliver immediate safety guidance
before unfinished caller intake, then resume intake.

Speech is rendered from immutable versioned templates in:

- `conversation/templates.py`
- `conversation/wording.py`
- `conversation/speech.py`

The speech validator rejects unqualified real-dispatch claims, invalid
question/action formatting, and templates that combine multiple instructions.
The terminal template is a deliberate simulation-qualified exception where
required.

## 11. Location Architecture

Location work begins after the exact raw location has been stored.

```text
Raw caller location
  + up to three temporary STT partial hypotheses
  -> optional Gemini structured normalization
  -> Mapbox Search Box forward search
  -> Malaysia-only filtering
  -> local candidate scoring
  -> confirmed / needs confirmation / needs repeat
```

The `LocationAgent` is created only when `MAPBOX_API_KEY` is configured. Gemini
normalization is optional and does not replace the raw caller-reported value.

Mapbox search is constrained to Malaysia and validates both country metadata
and coordinate bounds. Auto-confirmation requires a high-confidence POI or
address result. Weak or coarse results require caller confirmation. Repeatedly
unresolved searches produce an explicit unresolved state.

Stored location fields separate:

- Raw caller-reported text.
- Normalized location text.
- Geocoded address.
- Latitude and longitude.
- Resolution status.
- Resolution source.

Sources include caller voice, Mapbox auto-confirmation, caller confirmation,
and dispatcher confirmation.

### 11.1 Dispatcher correction

The active dashboard can search Mapbox candidates and select one for an active
incident. Selection includes a browser-generated UUID idempotency key. FastAPI
reruns the search, verifies the selected `mapbox_id`, serializes the mutation
through the orchestrator, updates the incident, completes the audited action,
and emits events. SSE then causes the dashboard to refetch the updated detail.

## 12. Dispatcher Authentication and Authorization

Dispatcher identity is managed by Supabase Auth. Authorized users require:

```json
{
  "app_metadata": {
    "roles": ["dispatcher"]
  }
}
```

Authorization is enforced at two independent boundaries:

1. Next.js verifies `auth.getUser()` and the protected role before rendering a
   platform page or proxying a dispatcher request.
2. FastAPI verifies the forwarded Supabase JWT before serving a dispatcher API.

FastAPI validates:

- JWKS signature using allowed asymmetric algorithms.
- Issuer.
- Audience.
- Expiration.
- Subject.
- The protected `app_metadata.roles` claim.

Missing or invalid tokens return 401, missing roles return 403, and unavailable
JWT verifier configuration returns 503. SSE stream lifetime is also bounded by
the JWT expiration.

## 13. Live Persistence and Events

### 13.1 Repository boundary

`persistence/repository.py` defines interfaces for:

- Incidents and optimistic versions.
- Caller-reported values.
- Final conversation turns.
- Agent and dispatcher actions.
- Retrieval attempts and immutable SOP locks.
- Location fields.
- Incident and global events.
- Terminal transitions.
- Retention.
- Scoped credentials.

The terminal archive uses a separate repository interface so live-call storage
cannot accidentally be redirected to the archive database.

### 13.2 In-memory implementation

`persistence/memory.py` stores all live data in process-local structures:

- Incidents.
- Final turns.
- Retrieval attempts.
- Actions.
- Events with monotonically increasing process-local IDs.
- Credential grants and SHA-256 token digests.

One `asyncio.Lock` serializes repository operations. Incident versions support
optimistic mutation and stale-version rejection. Terminal incidents are
otherwise immutable.

Live data expires 24 hours after incident creation. The application retention
loop periodically removes expired incidents and all associated turns,
retrievals, actions, events, and credentials.

### 13.3 Event stream

Repository and orchestrator operations emit events such as:

- Incident created, updated, closed, or killed.
- Final conversation turn recorded.
- Retrieval started or completed.
- Agent action reserved, completed, failed, or cancelled.
- Credential created, consumed, or revoked.
- Intake field updated.
- Policy locked.
- Location candidate, confirmation, or failure.

`GET /dispatch/events` streams those events as SSE:

```text
id: 17
event: incident.created
data: {"id":17,"incident_id":"...","type":"incident.created",...}
```

Cursor precedence is the explicit `cursor` query, then `Last-Event-ID`, then
zero. The stream replays available events in batches, polls while idle, emits a
heartbeat, and disables proxy buffering.

The feed is replayable only inside the current process and retention window.
Event IDs and history do not survive a backend restart.

## 14. Optional Terminal Archive

The archive repository is constructed only when an archive database URL is
configured. It is never called by an active conversation. A dispatcher must
explicitly archive an unexpired terminal incident.

The archive includes structured fields such as:

- Caller-reported name, location, and callback.
- Normalized/geocoded location and coordinates.
- Location status and source.
- SOP ID and language.
- Terminal status and closure reason.
- Incident timestamps and expiry.
- Dispatcher subject.

It excludes:

- Audio.
- Partial or final transcripts.
- Prompts.
- Provider payloads.
- Credentials.
- Retrieval attempts.
- Action and event histories.
- Arbitrary JSON.

The write is idempotent on incident ID. An identical retry reports that the row
already exists, while conflicting source data for the same incident is
rejected. The database table is immutable and accessible only through the
backend database credential.

Current archive schema requires both migrations:

```text
supabase/migrations/20260717010000_terminal_incident_archives.sql
supabase/migrations/20260719010000_location_archive_fields.sql
```

Expired archive deletion is opportunistic: archive operations purge expired
rows before writing. The live in-memory retention loop does not schedule archive
database purging.

## 15. External Services and Data Boundaries

| Service | Purpose | Data sent |
| --- | --- | --- |
| AssemblyAI | Streaming speech-to-text | Live caller PCM, stage prompt, and limited agent context |
| Cartesia | Streaming text-to-speech | Reviewed agent speech text and voice settings |
| Gemini Embeddings | Non-fast-path retrieval | Normalized emergency retrieval query |
| Gemini structured extraction | Name/callback fallback | Finalized field utterance when deterministic extraction fails |
| Gemini location correction | Optional normalization | Raw location and up to three partial hypotheses |
| Mapbox Search Box | Malaysian location candidates | Location search query |
| Supabase Auth/JWKS | Dispatcher identity | Authentication requests and signing-key retrieval |
| Supabase PostgreSQL | Explicit terminal archive | Structured terminal incident fields only |

Provider, database, and Gemini secrets remain backend-only. The frontend uses
only intended public Supabase and Mapbox tokens.

## 16. Security Boundaries

The active architecture includes these controls:

- Reusable caller call tokens remain in HTTP-only cookies.
- Backend credentials are stored as SHA-256 digests.
- Audio tickets are incident-bound, short-lived, and one-use.
- WebSocket origins are explicitly allowlisted.
- Only one audio socket may own an incident.
- Listening epochs prevent cross-turn audio acceptance.
- Dispatcher roles are verified independently by Next.js and FastAPI.
- Dispatcher roles come from protected `app_metadata`.
- JSON mutations require same-origin request metadata.
- Terminal transition revokes all incident credentials.
- Logs redact bearer values and ticket/token query parameters.
- Partial STT hypotheses are transient and not persisted.
- Active speech is constrained to reviewed policies and templates.

Public session creation is intentionally anonymous. CORS and origin validation
protect browser flows but are not authentication for non-browser clients. The
maximum active-call limit therefore also acts as a hard resource boundary, not
as abuse prevention.

## 17. Audio Cache

`voice/audio_cache.py` implements a process-wide, memory-only LRU cache for
Cartesia PCM. It has a configurable maximum byte size and is shared by gateway
instances inside the process.

The cache key includes template/version, language, voice, model, audio format,
and speed. Only exact immutable nonterminal templates without dynamic values
are cacheable. Caller-derived text and dynamic terminal assignment speech are
excluded.

The active runtime does not use the committed `.voice_cache/` PCM files and does
not persist newly generated cache entries to disk.

## 18. Configuration

### 18.1 Frontend

Primary frontend variables are documented in
`mers-ai-platform/.env.example`:

| Variable | Exposure | Purpose |
| --- | --- | --- |
| `RAG_API_URL` | Server-only | FastAPI HTTP base URL |
| `VOICE_PUBLIC_WS_URL` | Server-only | Preferred browser-reachable voice WebSocket origin |
| `NEXT_PUBLIC_VOICE_WS_URL` | Public fallback | Optional WebSocket-origin fallback |
| `NEXT_PUBLIC_SUPABASE_URL` | Public | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Public | Supabase anonymous key |
| `NEXT_PUBLIC_MAPBOX_TOKEN` | Public | Browser Mapbox GL token |

`VOICE_PUBLIC_WS_URL` must be browser-reachable. Hosted HTTPS deployments must
use `wss:` rather than an internal container hostname.

### 18.2 Backend

Backend configuration groups include:

- Runtime persistence, capacity, worker count, deadlines, and retention.
- Allowed frontend origins.
- AssemblyAI model and credentials.
- Cartesia model, voice, speed, and credentials.
- Gemini key, chat model, and retrieval thresholds.
- Mapbox server search key.
- Supabase JWT issuer and audience.
- Optional archive database URL.
- In-memory PCM cache size.

`voice/config.py` enforces these invariants:

- `VOICE_PERSISTENCE=memory`.
- `MAX_ACTIVE_CALLS` is between one and five.
- Credential, retention, and deadline values are positive.
- `WEB_CONCURRENCY=1`.

`GET /voice/readiness` returns 503 when required voice-provider configuration or
the live repository is unavailable. `GET /health` reports configuration state
without making optional Mapbox or archive services mandatory.

## 19. Runtime and Deployment Constraints

The backend is intentionally a single-worker, single-process live runtime.
Because incidents, credentials, orchestrators, sockets, event history, and the
audio cache are process-local, the architecture also effectively requires one
backend replica.

A backend restart loses:

- Active and recent unarchived incidents.
- Caller and audio credentials.
- Conversation orchestrators.
- Voice WebSocket ownership.
- SSE event history and event IDs.
- The in-memory audio cache.

Multiple replicas behind a normal load balancer would create separate incident
universes. Sticky sessions alone would not provide a unified dispatcher event
feed or incident list.

Horizontal scaling would require shared or explicitly partitioned equivalents
for:

- Incident and credential state.
- Event storage and replay.
- Orchestrator/actor ownership.
- WebSocket routing.
- Distributed capacity management.
- Locking or message delivery.

The committed SOP vector artifact is durable and reloads at startup. Explicitly
archived terminal records are also durable, subject to archive expiry handling.

## 20. Testing and Verification Boundaries

The backend pytest suite covers the active architecture, including:

- Session consent and scoped credentials.
- One-use audio tickets and WebSocket origin checks.
- Half-duplex epochs and playback acknowledgements.
- Provider cleanup and transcript non-disclosure.
- Serialized conversation transitions and duplicate finals.
- Intake extraction and retry behavior.
- Retrieval confidence, lexical fast paths, and artifact validation.
- All 23 policy mappings and detailed policy branches.
- Location scoring, confirmation, and dispatcher replacement.
- JWT validation and dispatcher role enforcement.
- Repository idempotency, versions, events, and retention.
- Terminal archive behavior and sanitized failures.
- In-memory audio-cache behavior.

The frontend currently has no unit or browser test framework. Its automated
checks are TypeScript, lint, and build verification:

```sh
cd mers-ai-platform
npx tsc --noEmit
npm run lint
npm run build
```

Backend checks run from the Python project:

```sh
cd mers-ai-rag-backend
source .venv/bin/activate
pytest -q
```

Optional live tests require billable provider credentials and must use fictional
caller data.

## 21. Legacy and Inactive Artifacts

Some committed files belong to earlier architectures and are not active runtime
entrypoints.

Frontend Vite artifacts:

- `mers-ai-platform/index.html`
- `mers-ai-platform/vite.config.ts`
- `mers-ai-platform/src/main.tsx`
- `mers-ai-platform/src/App.tsx`
- `mers-ai-platform/src/index.css`

The active frontend is the Next.js App Router application. TypeScript excludes
the old Vite entrypoints.

Backend legacy voice artifacts:

- `mers-ai-rag-backend/voice/gateway.py`
- `mers-ai-rag-backend/voice/session_manager.py`

The active router uses `AgentVoiceGateway`, `ConversationRegistry`, and
`ConversationOrchestrator`. The legacy gateway's transcript messages and
single-session manager do not describe the production path.

The historical migration
`supabase/migrations/20260717000000_phase4_voice_incidents.sql` defines database
tables for an earlier live-persistence design. No active runtime repository uses
those tables.

## 22. Current Architectural Caveats

- Frontend/backend contracts are maintained manually rather than generated from
  OpenAPI, so type drift must be checked during API changes.
- SSE cursors are stored in browser session storage, while backend event IDs
  restart with the process. A browser can retain a cursor that is ahead of a
  restarted backend's new event sequence until the cursor is cleared or IDs
  catch up. Initial list/detail loading still returns current in-memory state.
- Archive expiry is not continuously scheduled; expired rows are removed when
  another archive operation runs or an external purge invokes the repository.
- Public anonymous session creation can consume the small process-wide call
  capacity.
- The accepted API language values include `ms`, but the active template
  registry should be verified before relying on complete Malay call coverage.
- Reports and in-product documentation pages contain demonstration content and
  are not live analytics or operational subsystems.

## 23. End-to-End Summary

### Caller flow

```text
Public /voice page
  -> readiness check through Next.js
  -> consent and microphone permission
  -> create FastAPI incident through the BFF
  -> store call token in HTTP-only cookie
  -> exchange call token for one-use audio ticket
  -> connect browser directly to FastAPI WebSocket
  -> stream epoch-framed caller PCM to AssemblyAI
  -> serialize finalized STT through the orchestrator
  -> retrieve and lock a reviewed SOP policy
  -> synthesize reviewed speech through Cartesia
  -> wait for real browser playback drain each turn
  -> close or kill the in-memory incident
```

### Dispatcher flow

```text
Supabase-authenticated dispatcher
  -> protected Next.js dashboard
  -> BFF verifies role and forwards Supabase JWT
  -> FastAPI independently verifies JWT and role
  -> dashboard loads incident list and selected detail
  -> SSE events invalidate affected browser state
  -> browser refetches authoritative incident data
  -> dispatcher may correct location or stop the agent
  -> dispatcher may explicitly archive a terminal incident
```

The simplest architectural model is:

> Next.js secures and presents the system, FastAPI owns the live emergency
> simulation, one orchestrator serializes every call, hybrid retrieval selects
> a reviewed SOP policy, and only explicitly archived terminal structured data
> can leave process memory.
