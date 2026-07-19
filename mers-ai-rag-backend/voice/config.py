import os
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class VoiceProviderConfig:
    assemblyai_api_key: str | None
    cartesia_api_key: str | None
    cartesia_voice_id: str | None
    mapbox_api_key: str | None = None
    assemblyai_model: str = "universal-3-5-pro"
    cartesia_model: str = "sonic-3.5"
    cartesia_api_version: str = "2026-03-01"
    input_sample_rate: int = 16000
    output_sample_rate: int = 24000
    cartesia_speed: float = 1.5
    max_call_seconds: int = 600

    @classmethod
    def from_env(cls) -> "VoiceProviderConfig":
        return cls(
            assemblyai_api_key=os.getenv("ASSEMBLYAI_API_KEY"),
            cartesia_api_key=os.getenv("CARTESIA_API_KEY"),
            cartesia_voice_id=os.getenv("CARTESIA_VOICE_ID"),
            mapbox_api_key=os.getenv("MAPBOX_API_KEY"),
            assemblyai_model=os.getenv(
                "ASSEMBLYAI_SPEECH_MODEL", "universal-3-5-pro"
            ),
            cartesia_model=os.getenv("CARTESIA_MODEL_ID", "sonic-3.5"),
            cartesia_api_version=os.getenv(
                "CARTESIA_API_VERSION", "2026-03-01"
            ),
            cartesia_speed=float(os.getenv("CARTESIA_TTS_SPEED", "1.5")),
        )

    def missing_fields(self) -> list[str]:
        missing = []
        if not self.assemblyai_api_key:
            missing.append("ASSEMBLYAI_API_KEY")
        if not self.cartesia_api_key:
            missing.append("CARTESIA_API_KEY")
        if not self.cartesia_voice_id:
            missing.append("CARTESIA_VOICE_ID")
        return missing

    @property
    def ready(self) -> bool:
        return not self.missing_fields()


@dataclass(frozen=True)
class VoiceRuntimeConfig:
    persistence: Literal["memory"] = "memory"
    archive_database_url: str | None = None
    max_active_calls: int = 5
    call_credential_seconds: int = 3600
    audio_ticket_seconds: int = 30
    retention_poll_seconds: int = 300
    connection_deadline_seconds: float = 30.0
    worker_count: int = 1

    @classmethod
    def from_env(cls) -> "VoiceRuntimeConfig":
        persistence = os.getenv("VOICE_PERSISTENCE", "memory").strip().lower()
        if persistence != "memory":
            raise ValueError("VOICE_PERSISTENCE must be memory for the live call runtime")
        max_active = int(os.getenv("MAX_ACTIVE_CALLS", "5"))
        if not 1 <= max_active <= 5:
            raise ValueError("MAX_ACTIVE_CALLS must be between 1 and 5")
        archive_database_url = os.getenv("ARCHIVE_DATABASE_URL") or os.getenv(
            "DATABASE_URL"
        )
        call_seconds = int(os.getenv("VOICE_CALL_CREDENTIAL_SECONDS", "3600"))
        ticket_seconds = int(os.getenv("VOICE_AUDIO_TICKET_SECONDS", "30"))
        retention_seconds = int(os.getenv("VOICE_RETENTION_POLL_SECONDS", "300"))
        connection_deadline = float(
            os.getenv("VOICE_CONNECTION_DEADLINE_SECONDS", "30")
        )
        worker_count = int(os.getenv("WEB_CONCURRENCY", "1"))
        if min(call_seconds, ticket_seconds, retention_seconds) <= 0:
            raise ValueError("Voice credential and retention intervals must be positive")
        if connection_deadline <= 0:
            raise ValueError("VOICE_CONNECTION_DEADLINE_SECONDS must be positive")
        if worker_count != 1:
            raise ValueError(
                "WEB_CONCURRENCY must be 1 until distributed voice ownership is implemented"
            )
        return cls(
            persistence=persistence,
            archive_database_url=archive_database_url,
            max_active_calls=max_active,
            call_credential_seconds=call_seconds,
            audio_ticket_seconds=ticket_seconds,
            retention_poll_seconds=retention_seconds,
            connection_deadline_seconds=connection_deadline,
            worker_count=worker_count,
        )


def frontend_origins() -> set[str]:
    return {
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if origin.strip()
    }
