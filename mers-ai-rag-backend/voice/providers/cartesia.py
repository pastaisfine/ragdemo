import asyncio
import base64
import json
from dataclasses import dataclass
from time import perf_counter
from typing import AsyncIterator

import websockets
from websockets.asyncio.client import ClientConnection

from conversation.models import Language
from voice.config import VoiceProviderConfig


class CartesiaError(RuntimeError):
    pass


@dataclass(frozen=True)
class TTSChunk:
    audio: bytes
    first_audio_ms: float | None = None


class CartesiaStreamingClient:
    def __init__(self, config: VoiceProviderConfig) -> None:
        if not config.cartesia_api_key:
            raise ValueError("CARTESIA_API_KEY is required")
        if not config.cartesia_voice_id:
            raise ValueError("CARTESIA_VOICE_ID is required")
        self._config = config
        self._ws: ClientConnection | None = None
        self._generation_lock = asyncio.Lock()

    async def connect(self) -> None:
        self._ws = await websockets.connect(
            "wss://api.cartesia.ai/tts/websocket"
            f"?cartesia_version={self._config.cartesia_api_version}",
            additional_headers={"X-API-Key": self._config.cartesia_api_key},
            open_timeout=5,
            close_timeout=2,
            ping_interval=20,
            ping_timeout=20,
            max_size=2**22,
        )

    async def synthesize(
        self,
        text: str,
        context_id: str,
        sample_rate: int | None = None,
        language: Language = Language.ENGLISH,
    ) -> AsyncIterator[TTSChunk]:
        if not self._ws:
            raise CartesiaError("Cartesia is not connected")

        async with self._generation_lock:
            started_at = perf_counter()
            first_audio_sent = False
            await self._ws.send(
                json.dumps(
                    {
                        "model_id": self._config.cartesia_model,
                        "transcript": text,
                        "voice": {
                            "mode": "id",
                            "id": self._config.cartesia_voice_id,
                        },
                        "output_format": {
                            "container": "raw",
                            "encoding": "pcm_s16le",
                            "sample_rate": sample_rate
                            or self._config.output_sample_rate,
                        },
                        "language": language.value,
                        "context_id": context_id,
                        "continue": False,
                        "max_buffer_delay_ms": 0,
                        "generation_config": {
                            "emotion": "calm",
                            "speed": self._config.cartesia_speed,
                        },
                    }
                )
            )

            async for raw_message in self._ws:
                if isinstance(raw_message, bytes):
                    continue
                message = json.loads(raw_message)
                if message.get("context_id") not in (None, context_id):
                    continue
                message_type = message.get("type")
                if message_type == "error" or message.get("error"):
                    raise CartesiaError("Cartesia TTS generation failed")
                if message_type == "chunk" and message.get("data"):
                    audio = base64.b64decode(message["data"])
                    if audio:
                        first_audio_ms = None
                        if not first_audio_sent:
                            first_audio_sent = True
                            first_audio_ms = round(
                                (perf_counter() - started_at) * 1000, 2
                            )
                        yield TTSChunk(audio=audio, first_audio_ms=first_audio_ms)
                if message_type == "done" or message.get("done") is True:
                    return

            raise CartesiaError("Cartesia connection closed before TTS completed")

    async def close(self) -> None:
        ws = self._ws
        self._ws = None
        if ws:
            await ws.close()
