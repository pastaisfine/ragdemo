-- Structured post-call archive. No audio, transcripts, prompts, credentials,
-- retrieval attempts, provider payloads, or arbitrary JSON are stored here.

create table public.incident_archives (
    incident_id uuid primary key,
    caller_reported_name text,
    caller_reported_location text,
    caller_reported_callback text,
    sop_id text check (sop_id is null or length(btrim(sop_id)) > 0),
    language text not null check (language in ('en', 'ms')),
    status text not null check (status in ('closed', 'killed')),
    closure_reason text not null check (length(btrim(closure_reason)) > 0),
    incident_created_at timestamptz not null,
    incident_updated_at timestamptz not null,
    dispatcher_subject text not null check (length(btrim(dispatcher_subject)) > 0),
    archived_at timestamptz not null default clock_timestamp(),
    expires_at timestamptz not null,
    check (incident_updated_at >= incident_created_at),
    check (expires_at = incident_created_at + interval '24 hours'),
    check (archived_at < expires_at)
);

create index incident_archives_expiry_idx on public.incident_archives (expires_at);

create function public.phase4_prepare_incident_archive()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.archived_at := clock_timestamp();
    new.expires_at := new.incident_created_at + interval '24 hours';
    return new;
end;
$$;

create trigger incident_archives_prepare_insert
before insert on public.incident_archives
for each row execute function public.phase4_prepare_incident_archive();

create function public.phase4_reject_archive_update()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    raise exception 'incident archives are immutable';
end;
$$;

create trigger incident_archives_reject_update
before update on public.incident_archives
for each row execute function public.phase4_reject_archive_update();

alter table public.incident_archives enable row level security;
revoke all on public.incident_archives from anon, authenticated;
grant select, insert, delete on public.incident_archives to service_role;
