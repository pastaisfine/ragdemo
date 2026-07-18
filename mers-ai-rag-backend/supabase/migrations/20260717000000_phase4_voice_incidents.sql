-- Phase 4 voice incident persistence. This schema intentionally stores no audio,
-- partial transcripts, prompts, or provider request/response payloads.

create table public.incidents (
    id uuid primary key default gen_random_uuid(),
    status text not null default 'active'
        check (status in ('active', 'closed', 'killed')),
    version bigint not null default 0 check (version >= 0),
    language text not null check (language in ('en', 'ms')),
    consent_version text not null check (length(btrim(consent_version)) > 0),
    consent_accepted_at timestamptz not null,
    closure_reason text,
    -- These values are unverified statements made by the caller.
    caller_reported_name text,
    caller_reported_location text,
    caller_reported_callback text,
    sop_id text,
    created_at timestamptz not null default clock_timestamp(),
    updated_at timestamptz not null default clock_timestamp(),
    expires_at timestamptz not null default (clock_timestamp() + interval '24 hours'),
    check (expires_at = created_at + interval '24 hours'),
    check (updated_at >= created_at),
    check (
        (status = 'active' and closure_reason is null)
        or
        (status in ('closed', 'killed') and length(btrim(closure_reason)) > 0)
    )
);

create table public.conversation_turns (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references public.incidents(id) on delete cascade,
    idempotency_key text not null check (length(btrim(idempotency_key)) > 0),
    role text not null check (role in ('caller', 'agent')),
    content text not null check (role = 'caller' or length(btrim(content)) > 0),
    created_at timestamptz not null default clock_timestamp(),
    unique (incident_id, idempotency_key)
);

create table public.retrieval_attempts (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references public.incidents(id) on delete cascade,
    attempt integer not null check (attempt > 0),
    status text not null default 'started'
        check (status in ('started', 'completed')),
    selected_sop_id text,
    started_at timestamptz not null default clock_timestamp(),
    completed_at timestamptz,
    unique (incident_id, attempt),
    check (
        (status = 'started' and selected_sop_id is null and completed_at is null)
        or
        (status = 'completed' and length(btrim(selected_sop_id)) > 0 and completed_at is not null)
    ),
    check (completed_at is null or completed_at >= started_at)
);

create table public.agent_actions (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references public.incidents(id) on delete cascade,
    idempotency_key text not null check (length(btrim(idempotency_key)) > 0),
    action_type text not null check (length(btrim(action_type)) > 0),
    details jsonb not null default '{}'::jsonb check (jsonb_typeof(details) = 'object'),
    status text not null default 'reserved'
        check (status in ('reserved', 'completed', 'cancelled', 'failed')),
    result jsonb check (result is null or jsonb_typeof(result) = 'object'),
    created_at timestamptz not null default clock_timestamp(),
    completed_at timestamptz,
    cancelled_at timestamptz,
    unique (incident_id, idempotency_key),
    check (
        (status = 'reserved' and result is null and completed_at is null
            and cancelled_at is null)
        or
        (status = 'completed' and result is not null and completed_at is not null
            and cancelled_at is null)
        or
        (status = 'failed' and result is not null and completed_at is not null
            and cancelled_at is null)
        or
        (status = 'cancelled' and result is null and completed_at is null
            and cancelled_at is not null)
    ),
    check (completed_at is null or completed_at >= created_at),
    check (cancelled_at is null or cancelled_at >= created_at)
);

create table public.incident_events (
    id bigint generated always as identity primary key,
    incident_id uuid not null references public.incidents(id) on delete cascade,
    event_type text not null check (length(btrim(event_type)) > 0),
    data jsonb not null default '{}'::jsonb check (jsonb_typeof(data) = 'object'),
    created_at timestamptz not null default clock_timestamp()
);

create table public.voice_session_credentials (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references public.incidents(id) on delete cascade,
    token_digest bytea not null unique check (octet_length(token_digest) = 32),
    scope text not null check (length(btrim(scope)) > 0),
    created_at timestamptz not null default clock_timestamp(),
    expires_at timestamptz not null,
    revoked_at timestamptz,
    check (expires_at > created_at),
    check (revoked_at is null or revoked_at >= created_at)
);

create index incidents_active_created_idx
    on public.incidents (created_at desc) where status = 'active';
create index incidents_expiry_idx on public.incidents (expires_at);
create index conversation_turns_incident_created_idx
    on public.conversation_turns (incident_id, created_at);
create index retrieval_attempts_incident_started_idx
    on public.retrieval_attempts (incident_id, started_at);
create index agent_actions_incident_created_idx
    on public.agent_actions (incident_id, created_at);
create index incident_events_replay_idx
    on public.incident_events (incident_id, id);
create index voice_credentials_incident_idx
    on public.voice_session_credentials (incident_id, expires_at)
    where revoked_at is null;

create function public.phase4_guard_incident()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    if tg_op = 'INSERT' then
        new.expires_at := new.created_at + interval '24 hours';
        return new;
    end if;

    if new.id is distinct from old.id
       or new.created_at is distinct from old.created_at
       or new.expires_at is distinct from old.expires_at
       or new.language is distinct from old.language
       or new.consent_version is distinct from old.consent_version
       or new.consent_accepted_at is distinct from old.consent_accepted_at then
        raise exception 'incident identity, consent, language, and retention are immutable';
    end if;

    if old.sop_id is not null and new.sop_id is distinct from old.sop_id then
        raise exception 'incident SOP lock is immutable';
    end if;

    if old.status <> 'active' and new is distinct from old then
        raise exception 'terminal incidents are immutable';
    end if;

    if old.status <> new.status and new.status not in ('closed', 'killed') then
        raise exception 'invalid incident state transition';
    end if;

    return new;
end;
$$;

create trigger phase4_incident_guard
before insert or update on public.incidents
for each row execute function public.phase4_guard_incident();

create function public.phase4_revoke_credentials_on_terminal()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    if old.status = 'active' and new.status in ('closed', 'killed') then
        update public.voice_session_credentials
        set revoked_at = clock_timestamp()
        where incident_id = new.id and revoked_at is null;
    end if;
    return new;
end;
$$;

create trigger phase4_terminal_revoke_credentials
after update of status on public.incidents
for each row execute function public.phase4_revoke_credentials_on_terminal();

create function public.phase4_require_active_incident()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
    incident_status text;
    incident_sop_id text;
begin
    select status, sop_id into incident_status, incident_sop_id
    from public.incidents
    where id = new.incident_id;

    if incident_status is distinct from 'active'
       and not (
           tg_table_name = 'agent_actions'
           and tg_op = 'UPDATE'
           and new.action_type = 'stop_agent'
       ) then
        raise exception 'incident is not active';
    end if;
    if tg_table_name = 'retrieval_attempts'
       and new.status = 'completed'
       and incident_sop_id is distinct from new.selected_sop_id then
        raise exception 'completed retrieval must match the incident SOP lock';
    end if;
    return new;
end;
$$;

create trigger phase4_final_turn_active
before insert or update on public.conversation_turns
for each row execute function public.phase4_require_active_incident();
create trigger phase4_retrieval_active
before insert or update on public.retrieval_attempts
for each row execute function public.phase4_require_active_incident();
create trigger phase4_action_active
before insert or update on public.agent_actions
for each row execute function public.phase4_require_active_incident();

create function public.phase4_guard_final_record()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    if tg_table_name = 'conversation_turns' then
        raise exception 'final conversation turns are immutable';
    end if;

    if new.id is distinct from old.id
       or new.incident_id is distinct from old.incident_id
       or new.created_at is distinct from old.created_at then
        raise exception 'record identity is immutable';
    end if;

    if tg_table_name = 'retrieval_attempts' then
        if new.attempt is distinct from old.attempt
           or new.started_at is distinct from old.started_at
           or old.status = 'completed' and new is distinct from old
           or old.status = 'started' and new.status <> 'completed' then
            raise exception 'invalid retrieval lifecycle update';
        end if;
    elsif tg_table_name = 'agent_actions' then
        if new.idempotency_key is distinct from old.idempotency_key
           or new.action_type is distinct from old.action_type
           or new.details is distinct from old.details
           or old.status in ('completed', 'cancelled', 'failed') and new is distinct from old
           or old.status = 'reserved' and new.status not in ('completed', 'cancelled', 'failed') then
            raise exception 'invalid action lifecycle update';
        end if;
    end if;

    return new;
end;
$$;

create trigger phase4_turn_immutable
before update on public.conversation_turns
for each row execute function public.phase4_guard_final_record();
create trigger phase4_retrieval_lifecycle
before update on public.retrieval_attempts
for each row execute function public.phase4_guard_final_record();
create trigger phase4_action_lifecycle
before update on public.agent_actions
for each row execute function public.phase4_guard_final_record();

create function public.phase4_guard_credential()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
begin
    select * into incident_row
    from public.incidents
    where id = new.incident_id;

    if tg_op = 'INSERT' then
        if incident_row.status is distinct from 'active'
           or incident_row.expires_at <= clock_timestamp() then
            raise exception 'incident is not active';
        end if;
        new.expires_at := least(new.expires_at, incident_row.expires_at);
    else
        if new.id is distinct from old.id
           or new.incident_id is distinct from old.incident_id
           or new.token_digest is distinct from old.token_digest
           or new.scope is distinct from old.scope
           or new.created_at is distinct from old.created_at
           or new.expires_at is distinct from old.expires_at
           or old.revoked_at is not null and new.revoked_at is distinct from old.revoked_at then
            raise exception 'credential grants are immutable except for first revocation';
        end if;
    end if;
    return new;
end;
$$;

create trigger phase4_credential_guard
before insert or update on public.voice_session_credentials
for each row execute function public.phase4_guard_credential();

create function public.phase4_immutable_event()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    raise exception 'incident events are immutable';
end;
$$;

create trigger phase4_event_immutable
before update on public.incident_events
for each row execute function public.phase4_immutable_event();

alter table public.incidents enable row level security;
alter table public.conversation_turns enable row level security;
alter table public.retrieval_attempts enable row level security;
alter table public.agent_actions enable row level security;
alter table public.incident_events enable row level security;
alter table public.voice_session_credentials enable row level security;

revoke all on table public.incidents from anon, authenticated;
revoke all on table public.conversation_turns from anon, authenticated;
revoke all on table public.retrieval_attempts from anon, authenticated;
revoke all on table public.agent_actions from anon, authenticated;
revoke all on table public.incident_events from anon, authenticated;
revoke all on table public.voice_session_credentials from anon, authenticated;
revoke all on sequence public.incident_events_id_seq from anon, authenticated;

grant all on table public.incidents to service_role;
grant all on table public.conversation_turns to service_role;
grant all on table public.retrieval_attempts to service_role;
grant all on table public.agent_actions to service_role;
grant all on table public.incident_events to service_role;
grant all on table public.voice_session_credentials to service_role;
grant usage, select on sequence public.incident_events_id_seq to service_role;

create policy phase4_service_incidents on public.incidents
    for all to service_role using (true) with check (true);
create policy phase4_service_turns on public.conversation_turns
    for all to service_role using (true) with check (true);
create policy phase4_service_retrievals on public.retrieval_attempts
    for all to service_role using (true) with check (true);
create policy phase4_service_actions on public.agent_actions
    for all to service_role using (true) with check (true);
create policy phase4_service_events on public.incident_events
    for all to service_role using (true) with check (true);
create policy phase4_service_credentials on public.voice_session_credentials
    for all to service_role using (true) with check (true);
