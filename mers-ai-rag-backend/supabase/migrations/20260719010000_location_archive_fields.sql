-- Structured location resolution fields. Raw caller text remains separate from
-- normalized/search output and dispatcher-confirmed coordinates.

alter table public.incident_archives
    add column if not exists latitude double precision,
    add column if not exists longitude double precision,
    add column if not exists geocoded_address text,
    add column if not exists normalized_location text,
    add column if not exists location_status text not null default 'unavailable',
    add column if not exists location_source text;

alter table public.incident_archives
    add constraint incident_archives_coordinates_pair_check
    check ((latitude is null) = (longitude is null));
