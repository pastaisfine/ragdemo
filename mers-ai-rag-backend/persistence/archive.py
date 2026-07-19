from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Mapping

import psycopg
from psycopg.rows import dict_row

from persistence.models import (
    ArchiveWriteResult,
    IncidentArchive,
    IncidentArchiveInput,
    IncidentStatus,
)
from persistence.repository import (
    ArchiveConflictError,
    ArchivePersistenceUnavailableError,
)


class PsycopgIncidentArchiveRepository:
    """Post-call structured archive; never used by the live conversation runtime."""

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url.replace(
            "postgresql+psycopg://", "postgresql://", 1
        )

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[psycopg.AsyncConnection[dict[str, Any]]]:
        try:
            connection = await psycopg.AsyncConnection.connect(
                self._database_url,
                row_factory=dict_row,
                connect_timeout=5,
            )
        except psycopg.Error as exc:
            raise ArchivePersistenceUnavailableError(
                "Incident archive storage is unavailable."
            ) from exc
        try:
            async with connection.transaction():
                yield connection
        finally:
            await connection.close()

    @staticmethod
    def _archive(row: Mapping[str, Any]) -> IncidentArchive:
        return IncidentArchive(
            incident_id=row["incident_id"],
            status=IncidentStatus(row["status"]),
            archived_at=row["archived_at"],
            expires_at=row["expires_at"],
            dispatcher_subject=row["dispatcher_subject"],
        )

    @staticmethod
    def _source_values(record: IncidentArchiveInput) -> tuple[Any, ...]:
        return (
            record.caller_reported_name,
            record.caller_reported_location,
            record.caller_reported_callback,
            record.latitude,
            record.longitude,
            record.geocoded_address,
            record.normalized_location,
            record.location_status,
            record.location_source,
            record.sop_id,
            record.language,
            record.status.value,
            record.closure_reason,
            record.incident_created_at,
            record.incident_updated_at,
            record.expires_at,
        )

    async def archive(self, record: IncidentArchiveInput) -> ArchiveWriteResult:
        if record.status is IncidentStatus.ACTIVE or not record.closure_reason.strip():
            raise ValueError("Only terminal incidents can be archived")
        try:
            async with self._transaction() as connection:
                await connection.execute(
                    "DELETE FROM public.incident_archives WHERE expires_at <= clock_timestamp()"
                )
                inserted = await (
                    await connection.execute(
                        """
                        INSERT INTO public.incident_archives (
                            incident_id, caller_reported_name,
                            caller_reported_location, caller_reported_callback,
                            latitude, longitude, geocoded_address,
                            normalized_location, location_status, location_source,
                            sop_id, language, status, closure_reason,
                            incident_created_at, incident_updated_at, expires_at,
                            dispatcher_subject
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s, %s, %s
                        )
                        ON CONFLICT (incident_id) DO NOTHING
                        RETURNING *
                        """,
                        (
                            record.incident_id,
                            record.caller_reported_name,
                            record.caller_reported_location,
                            record.caller_reported_callback,
                            record.latitude,
                            record.longitude,
                            record.geocoded_address,
                            record.normalized_location,
                            record.location_status,
                            record.location_source,
                            record.sop_id,
                            record.language,
                            record.status.value,
                            record.closure_reason,
                            record.incident_created_at,
                            record.incident_updated_at,
                            record.expires_at,
                            record.dispatcher_subject,
                        ),
                    )
                ).fetchone()
                if inserted is not None:
                    return ArchiveWriteResult(self._archive(inserted), created=True)

                existing = await (
                    await connection.execute(
                        "SELECT * FROM public.incident_archives WHERE incident_id = %s",
                        (record.incident_id,),
                    )
                ).fetchone()
                if existing is None:
                    raise ArchivePersistenceUnavailableError(
                        "Incident archive storage is unavailable."
                    )
                existing_source = (
                    existing["caller_reported_name"],
                    existing["caller_reported_location"],
                    existing["caller_reported_callback"],
                    existing["latitude"],
                    existing["longitude"],
                    existing["geocoded_address"],
                    existing["normalized_location"],
                    existing["location_status"],
                    existing["location_source"],
                    existing["sop_id"],
                    existing["language"],
                    existing["status"],
                    existing["closure_reason"],
                    existing["incident_created_at"],
                    existing["incident_updated_at"],
                    existing["expires_at"],
                )
                if existing_source != self._source_values(record):
                    raise ArchiveConflictError(
                        "The incident archive ID already has different terminal data."
                    )
                return ArchiveWriteResult(self._archive(existing), created=False)
        except (ArchiveConflictError, ArchivePersistenceUnavailableError):
            raise
        except psycopg.Error as exc:
            raise ArchivePersistenceUnavailableError(
                "Incident archive storage is unavailable."
            ) from exc

    async def purge_expired(self) -> int:
        try:
            async with self._transaction() as connection:
                cursor = await connection.execute(
                    "DELETE FROM public.incident_archives WHERE expires_at <= clock_timestamp()"
                )
                return cursor.rowcount
        except ArchivePersistenceUnavailableError:
            raise
        except psycopg.Error as exc:
            raise ArchivePersistenceUnavailableError(
                "Incident archive storage is unavailable."
            ) from exc
