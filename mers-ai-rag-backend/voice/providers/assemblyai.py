import json
import asyncio
from dataclasses import dataclass
from typing import AsyncIterator
from urllib.parse import urlencode

import websockets
from websockets.asyncio.client import ClientConnection

from conversation.models import Language
from voice.config import VoiceProviderConfig
from voice.session_manager import GREETING


EMERGENCY_KEYTERMS = (
    "MERS 999",
    "Bomba",
    "CPR",
    "AED",
)

_STAGE_PROMPTS = {
    "emergency": "Malaysian emergency call describing the incident in English.",
    "caller_name": "Caller is answering with their personal name.",
    "exact_location": (
        "Caller is stating a Malaysian place name, landmark, mall, street, "
        "neighborhood, or address in English with possible Malay proper nouns."
    ),
    "callback_number": "Caller is stating a callback telephone number digit by digit.",
    "location_confirmation": "Caller is answering yes or no about a Malaysian location.",
    "location_repeat": (
        "Caller is repeating a Malaysian place, landmark, mall, street, or address."
    ),
    "clarification": "Caller is clarifying the emergency incident.",
    "policy": "Caller is answering a short emergency guidance question.",
}


class AssemblyAIError(RuntimeError):
    pass


@dataclass(frozen=True)
class STTEvent:
    type: str
    turn_id: str | None = None
    text: str | None = None


class AssemblyAIStreamingClient:
    def __init__(self, config: VoiceProviderConfig) -> None:
        if not config.assemblyai_api_key:
            raise ValueError("ASSEMBLYAI_API_KEY is required")
        self._config = config
        self._ws: ClientConnection | None = None
        self._send_lock = asyncio.Lock()

    async def connect(self, language: Language) -> None:
        params = urlencode(
            {
                "speech_model": self._config.assemblyai_model,
                "sample_rate": self._config.input_sample_rate,
                "encoding": "pcm_s16le",
                "language_codes": json.dumps([language.value]),
                "mode": "balanced",
                "min_turn_silence": 400,
                "max_turn_silence": 1000,
                "interruption_delay": 200,
                "include_partial_turns": "true",
                "continuous_partials": "true",
                "prompt": _STAGE_PROMPTS["emergency"],
                "agent_context": GREETING,
                "keyterms_prompt": json.dumps(EMERGENCY_KEYTERMS),
                "inactivity_timeout": self._config.max_call_seconds,
            }
        )
        self._ws = await websockets.connect(
            f"wss://streaming.assemblyai.com/v3/ws?{params}",
            additional_headers={"Authorization": self._config.assemblyai_api_key},
            open_timeout=5,
            close_timeout=2,
            ping_interval=20,
            ping_timeout=20,
            max_size=2**20,
        )

    async def send_audio(self, audio: bytes) -> None:
        if not self._ws:
            raise AssemblyAIError("AssemblyAI is not connected")
        async with self._send_lock:
            await self._ws.send(audio)

    async def update_configuration(
        self, *, expected_input: str, agent_context: str
    ) -> None:
        if not self._ws:
            raise AssemblyAIError("AssemblyAI is not connected")
        location_stage = expected_input in {
            "exact_location",
            "location_confirmation",
            "location_repeat",
        }
        keyterms = [] if location_stage or expected_input != "emergency" else list(
            EMERGENCY_KEYTERMS
        )
        payload = {
            "type": "UpdateConfiguration",
            "prompt": _STAGE_PROMPTS.get(
                expected_input, "Malaysian emergency voice call in English."
            ),
            "agent_context": agent_context,
            "keyterms_prompt": keyterms,
            "min_turn_silence": 400,
            "max_turn_silence": 1000,
        }
        async with self._send_lock:
            await self._ws.send(json.dumps(payload))

    async def receive_events(self) -> AsyncIterator[STTEvent]:
        if not self._ws:
            raise AssemblyAIError("AssemblyAI is not connected")

        async for raw_message in self._ws:
            if isinstance(raw_message, bytes):
                continue
            message = json.loads(raw_message)
            message_type = message.get("type")
            if message_type == "Begin":
                yield STTEvent(type="connected")
                continue
            if message_type == "Termination":
                yield STTEvent(type="terminated")
                return
            if message_type == "Error" or message.get("error"):
                raise AssemblyAIError("AssemblyAI streaming error")
            if message_type != "Turn":
                continue

            transcript = str(message.get("transcript") or "").strip()
            if not transcript:
                continue
            turn_id = f"assemblyai-{message.get('turn_order', 0)}"
            event_type = "final" if message.get("end_of_turn") else "partial"
            yield STTEvent(type=event_type, turn_id=turn_id, text=transcript)

    async def close(self) -> None:
        ws = self._ws
        self._ws = None
        if not ws:
            return
        try:
            await ws.send(json.dumps({"type": "Terminate"}))
        except Exception:
            pass
        await ws.close()
