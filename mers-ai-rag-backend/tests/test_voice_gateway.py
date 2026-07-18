import asyncio
import json

import pytest

from voice.config import VoiceProviderConfig
from voice.config import VoiceRuntimeConfig
from voice.gateway import VoiceGateway
from voice.models import SessionStatus
from voice.providers.assemblyai import STTEvent
from voice.providers.cartesia import TTSChunk
from voice.session_manager import VoiceSessionManager


def _config(**overrides) -> VoiceProviderConfig:
    values = {
        "assemblyai_api_key": "assembly-secret",
        "cartesia_api_key": "cartesia-secret",
        "cartesia_voice_id": "voice-id",
        "max_call_seconds": 600,
    }
    values.update(overrides)
    return VoiceProviderConfig(**values)


def _retriever(query: str, request_id: str | None):
    del request_id
    return {
        "best_match": {
            "sop_id": "MED-CARDIAC-ARREST-001",
            "skill_name": "Adult Cardiac Arrest / Not Breathing",
            "emergency_type": "medical",
            "priority_level": "P1",
            "full_sop_ref": "MED-001-CARDIAC-ARREST.md",
        },
        "all_matches": [],
        "full_sop": "# MED-001",
    }, {
        "confidence": "strong",
        "should_generate": True,
        "reason": "Sources agree.",
        "reason_code": "source_agreement",
    }


class FakeWebSocket:
    def __init__(self, messages=None, origin="http://localhost:3000") -> None:
        self.headers = {"origin": origin} if origin else {}
        self.messages = asyncio.Queue()
        for message in messages or []:
            self.messages.put_nowait(message)
        self.sent = []
        self.accepted = False
        self.close_code = None

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, payload) -> None:
        self.sent.append(("json", payload))

    async def send_bytes(self, payload) -> None:
        self.sent.append(("bytes", payload))

    async def receive(self):
        return await self.messages.get()

    async def close(self, code=1000, reason=None) -> None:
        self.close_code = code


class FakeAssemblyAI:
    def __init__(self, config) -> None:
        del config
        self.connected = False
        self.closed = False
        self.audio = []
        self.audio_received = asyncio.Event()

    async def connect(self, language) -> None:
        self.language = language
        self.connected = True

    async def send_audio(self, audio: bytes) -> None:
        self.audio.append(audio)
        self.audio_received.set()

    async def receive_events(self):
        yield STTEvent(type="connected")
        await self.audio_received.wait()
        yield STTEvent(
            type="partial", turn_id="assemblyai-1", text="My father collapsed"
        )
        yield STTEvent(
            type="final",
            turn_id="assemblyai-1",
            text="My father collapsed and is not breathing.",
        )
        yield STTEvent(type="terminated")

    async def close(self) -> None:
        self.closed = True


class FakeCartesia:
    def __init__(self, config) -> None:
        del config
        self.connected = False
        self.closed = False
        self.requests = []

    async def connect(self) -> None:
        self.connected = True

    async def synthesize(self, text: str, context_id: str):
        self.requests.append((text, context_id))
        yield TTSChunk(audio=b"greeting-pcm", first_audio_ms=1.0)

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_gateway_enforces_greeting_half_duplex_and_forwards_transcript():
    manager = VoiceSessionManager(retriever=_retriever)
    created = await manager.create_session()
    providers = {}

    def assembly_factory(config):
        providers["assembly"] = FakeAssemblyAI(config)
        return providers["assembly"]

    def cartesia_factory(config):
        providers["cartesia"] = FakeCartesia(config)
        return providers["cartesia"]

    gateway = VoiceGateway(
        manager,
        config_factory=_config,
        assembly_factory=assembly_factory,
        cartesia_factory=cartesia_factory,
    )
    websocket = FakeWebSocket(
        messages=[
            {"type": "websocket.receive", "text": json.dumps({"type": "playback.drained"})},
            {"type": "websocket.receive", "bytes": b"caller-pcm"},
        ]
    )

    await gateway.handle(websocket, created.session_id)

    json_events = [payload for kind, payload in websocket.sent if kind == "json"]
    event_types = [event["type"] for event in json_events]
    binary_index = next(
        index for index, (kind, _) in enumerate(websocket.sent) if kind == "bytes"
    )
    listening_index = next(
        index
        for index, (kind, payload) in enumerate(websocket.sent)
        if kind == "json" and payload["type"] == "voice.listening"
    )
    snapshot = await manager.get_snapshot(created.session_id)

    assert websocket.accepted is True
    assert event_types[:5] == [
        "voice.connecting",
        "voice.connected",
        "tts.started",
        "tts.ended",
        "voice.listening",
    ]
    assert binary_index < listening_index
    assert providers["assembly"].audio == [b"caller-pcm"]
    assert providers["assembly"].closed is True
    assert providers["cartesia"].closed is True
    assert "stt.partial" in event_types
    assert "stt.final" in event_types
    assert snapshot.status == SessionStatus.ENDED
    assert snapshot.retrieval_attempts == 1
    assert snapshot.transcript_entries[-1].text.endswith("not breathing.")


@pytest.mark.asyncio
async def test_gateway_rejects_disallowed_origin_before_provider_creation():
    manager = VoiceSessionManager(retriever=_retriever)
    created = await manager.create_session()
    gateway = VoiceGateway(manager, config_factory=_config)
    websocket = FakeWebSocket(origin="https://attacker.example")

    await gateway.handle(websocket, created.session_id)

    assert websocket.accepted is True
    assert websocket.close_code == 1008
    assert (await manager.get_snapshot(created.session_id)).status == SessionStatus.CONNECTED


def test_readiness_lists_only_missing_server_configuration():
    gateway = VoiceGateway(
        VoiceSessionManager(retriever=_retriever),
        config_factory=lambda: _config(
            assemblyai_api_key=None,
            cartesia_voice_id=None,
        ),
    )

    readiness = gateway.readiness()

    assert readiness.ready is False
    assert readiness.missing == ["ASSEMBLYAI_API_KEY", "CARTESIA_VOICE_ID"]
    assert readiness.assemblyai_model == "universal-3-5-pro"
    assert readiness.cartesia_model == "sonic-3.5"


def test_runtime_config_rejects_multiple_workers(monkeypatch):
    monkeypatch.setenv("VOICE_PERSISTENCE", "memory")
    monkeypatch.setenv("WEB_CONCURRENCY", "2")

    with pytest.raises(ValueError, match="WEB_CONCURRENCY must be 1"):
        VoiceRuntimeConfig.from_env()
