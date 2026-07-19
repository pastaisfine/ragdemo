import asyncio
import json
import struct
from uuid import uuid4

import pytest
from types import SimpleNamespace

from conversation import End, Language, Listen, Speak
from conversation.templates import get_template
from voice.agent_gateway import AgentVoiceGateway
from voice.audio_cache import AudioCache
from voice.config import VoiceProviderConfig
from voice.providers.assemblyai import STTEvent
from voice.providers.cartesia import TTSChunk
from voice.providers.lifecycle import connect_provider_pair


def _config() -> VoiceProviderConfig:
    return VoiceProviderConfig(
        assemblyai_api_key="assembly-secret",
        cartesia_api_key="cartesia-secret",
        cartesia_voice_id="voice-id",
        max_call_seconds=600,
    )


def _speak(playback_id: str, template_id: str) -> Speak:
    template = get_template(template_id, Language.ENGLISH)
    return Speak(
        playback_id=playback_id,
        template=template.template_id,
        version=template.version,
        language=template.language,
        text=template.text,
        source="critical_template",
        terminal=template.terminal,
    )


def test_gateway_default_cache_is_memory_only(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE_AUDIO_CACHE_DIR", str(tmp_path))

    gateway = AgentVoiceGateway(FakeRegistry(uuid4(), FakeOrchestrator()))

    assert gateway._audio_cache.disk_enabled is False


def _audio_frame(epoch: int, sequence: int, pcm: bytes) -> bytes:
    return struct.pack("!4sII", b"MERS", epoch, sequence) + pcm


class FakeWebSocket:
    def __init__(self) -> None:
        self.headers = {"origin": "http://localhost:3000"}
        self.received = asyncio.Queue()
        self.sent = []
        self.changed = asyncio.Event()
        self.accepted = False
        self.close_code = None

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, payload) -> None:
        self.sent.append(("json", payload))
        self.changed.set()

    async def send_bytes(self, payload) -> None:
        self.sent.append(("bytes", payload))
        self.changed.set()

    async def receive(self):
        return await self.received.get()

    async def close(self, code=1000, reason=None) -> None:
        del reason
        self.close_code = code

    def put_json(self, payload) -> None:
        self.received.put_nowait(
            {"type": "websocket.receive", "text": json.dumps(payload)}
        )

    def put_audio(self, audio: bytes) -> None:
        self.received.put_nowait({"type": "websocket.receive", "bytes": audio})

    async def wait_for_json(self, event_type: str, count: int = 1):
        while True:
            matches = [
                payload
                for kind, payload in self.sent
                if kind == "json" and payload.get("type") == event_type
            ]
            if len(matches) >= count:
                return matches[count - 1]
            self.changed.clear()
            await asyncio.wait_for(self.changed.wait(), timeout=1)


class FakeAssemblyAI:
    def __init__(self, config) -> None:
        del config
        self.events = asyncio.Queue()
        self.audio = []
        self.audio_sent = asyncio.Event()
        self.connected = False
        self.closed = False
        self.configuration_updates = []

    async def connect(self, language) -> None:
        self.language = language
        self.connected = True

    async def send_audio(self, audio: bytes) -> None:
        self.audio.append(audio)
        self.audio_sent.set()

    async def update_configuration(self, **values) -> None:
        self.configuration_updates.append(values)

    async def receive_events(self):
        yield STTEvent(type="connected")
        while True:
            event = await self.events.get()
            if event is None:
                return
            yield event

    async def close(self) -> None:
        self.closed = True


class FakeCartesia:
    def __init__(self, config, *, block_first=False) -> None:
        del config
        self.connected = False
        self.closed = False
        self.requests = []
        self.release_first = asyncio.Event()
        self.block_first = block_first

    async def connect(self) -> None:
        self.connected = True

    async def synthesize(self, text, context_id, sample_rate=None, language=None):
        del sample_rate
        self.requests.append((text, context_id, language))
        yield TTSChunk(audio=f"audio:{context_id}".encode())
        if self.block_first and len(self.requests) == 1:
            await self.release_first.wait()

    async def close(self) -> None:
        self.closed = True


class FakeOrchestrator:
    def __init__(self) -> None:
        self.outbound = asyncio.Queue()
        self.outbound.put_nowait(_speak("greeting", "system.training_greeting"))
        self.pending = "greeting"
        self.drain_calls = []
        self.finals = []
        self.ended = False

    async def next_outbound_command(self):
        return await self.outbound.get()

    async def snapshot(self):
        return SimpleNamespace(language=Language.ENGLISH)

    async def playback_drained(self, playback_id: str) -> bool:
        self.drain_calls.append(playback_id)
        if playback_id != self.pending:
            return False
        if playback_id == "greeting":
            self.pending = None
            await self.outbound.put(Listen(listening_epoch=1))
        elif playback_id == "agent-1":
            self.pending = None
            await self.outbound.put(Listen(listening_epoch=2))
        return True

    async def submit_finalized_stt(
        self, turn_id: str, text: str, *, partial_transcripts=()
    ) -> bool:
        self.finals.append((turn_id, text, tuple(partial_transcripts)))
        self.pending = "agent-1"
        await self.outbound.put(_speak("agent-1", "intake.caller_name"))
        return True

    async def caller_end(self):
        if not self.ended:
            self.ended = True
            await self.outbound.put(End(reason="caller_ended"))


class FakeRegistry:
    def __init__(self, incident_id, orchestrator) -> None:
        self.incident_id = incident_id
        self.orchestrator = orchestrator

    async def mark_connected(self, incident_id):
        assert incident_id == self.incident_id
        return self.orchestrator


@pytest.mark.asyncio
async def test_multi_turn_gateway_is_half_duplex_and_never_leaks_speech_text():
    AudioCache.clear()
    incident_id = uuid4()
    orchestrator = FakeOrchestrator()
    websocket = FakeWebSocket()
    providers = {}

    def assembly_factory(config):
        providers["assembly"] = FakeAssemblyAI(config)
        return providers["assembly"]

    def cartesia_factory(config):
        providers["cartesia"] = FakeCartesia(config, block_first=True)
        return providers["cartesia"]

    gateway = AgentVoiceGateway(
        FakeRegistry(incident_id, orchestrator),
        config_factory=_config,
        assembly_factory=assembly_factory,
        cartesia_factory=cartesia_factory,
    )
    handle = asyncio.create_task(gateway.handle(websocket, str(incident_id)))

    greeting_started = await websocket.wait_for_json("tts.started")
    websocket.put_audio(b"pcm-while-speaking")
    await asyncio.sleep(0)
    assert providers["assembly"].audio == []
    providers["cartesia"].release_first.set()
    await websocket.wait_for_json("tts.ended")

    websocket.put_json({"type": "playback.drained", "playback_id": "stale"})
    await asyncio.sleep(0)
    websocket.put_json(
        {
            "type": "playback.drained",
            "playback_id": greeting_started["playback_id"],
        }
    )
    listening = await websocket.wait_for_json("voice.listening")
    assert listening["listening_epoch"] == 1
    assert orchestrator.drain_calls == ["stale", "greeting"]

    websocket.put_audio(_audio_frame(1, 0, b"caller-pcm"))
    await asyncio.wait_for(providers["assembly"].audio_sent.wait(), timeout=1)
    providers["assembly"].events.put_nowait(
        STTEvent(type="partial", turn_id="assemblyai-7", text="secret partial")
    )
    providers["assembly"].events.put_nowait(
        STTEvent(type="final", turn_id="assemblyai-7", text="secret final")
    )
    processing = await websocket.wait_for_json("voice.processing")
    assert processing == {"type": "voice.processing", "listening_epoch": 1}
    websocket.put_audio(b"pcm-while-processing")

    agent_started = await websocket.wait_for_json("tts.started", count=2)
    providers["assembly"].events.put_nowait(
        STTEvent(type="final", turn_id="assemblyai-8", text="out of phase")
    )
    await asyncio.sleep(0)
    await websocket.wait_for_json("tts.ended", count=2)
    websocket.put_json(
        {
            "type": "playback.drained",
            "playback_id": agent_started["playback_id"],
        }
    )
    second_listen = await websocket.wait_for_json("voice.listening", count=2)
    assert second_listen["listening_epoch"] == 2
    websocket.put_audio(_audio_frame(1, 1, b"stale-epoch-pcm"))
    providers["assembly"].events.put_nowait(
        STTEvent(type="final", turn_id="assemblyai-7", text="delayed duplicate")
    )
    providers["assembly"].events.put_nowait(
        STTEvent(type="final", turn_id="assemblyai-8", text="delayed out of phase")
    )
    await asyncio.sleep(0)
    assert providers["assembly"].audio == [b"caller-pcm"]
    assert orchestrator.finals == [
        ("listen-1:assemblyai-7", "secret final", ("secret partial",))
    ]
    assert providers["assembly"].language is Language.ENGLISH

    websocket.put_json({"type": "caller.stop"})
    ended = await websocket.wait_for_json("session.ended")
    await asyncio.wait_for(handle, timeout=1)

    serialized_json = json.dumps(
        [payload for kind, payload in websocket.sent if kind == "json"]
    )
    assert "secret partial" not in serialized_json
    assert "secret final" not in serialized_json
    assert get_template("system.training_greeting", Language.ENGLISH).text not in serialized_json
    assert ended == {"type": "session.ended", "reason": "caller_ended"}
    assert providers["assembly"].closed is True
    assert providers["cartesia"].closed is True


@pytest.mark.asyncio
async def test_writer_failure_does_not_block_gateway_cleanup():
    class FailedWriterWebSocket(FakeWebSocket):
        async def send_json(self, payload) -> None:
            del payload
            raise RuntimeError("writer failed")

    incident_id = uuid4()
    orchestrator = FakeOrchestrator()
    websocket = FailedWriterWebSocket()
    providers = {}

    def assembly_factory(config):
        providers["assembly"] = FakeAssemblyAI(config)
        return providers["assembly"]

    def cartesia_factory(config):
        providers["cartesia"] = FakeCartesia(config)
        return providers["cartesia"]

    gateway = AgentVoiceGateway(
        FakeRegistry(incident_id, orchestrator),
        config_factory=_config,
        assembly_factory=assembly_factory,
        cartesia_factory=cartesia_factory,
    )

    await asyncio.wait_for(gateway.handle(websocket, incident_id), timeout=1)

    assert providers["assembly"].closed is True
    assert providers["cartesia"].closed is True
    assert websocket.close_code == 1000


@pytest.mark.asyncio
async def test_provider_connect_failure_cancels_and_awaits_sibling():
    sibling_started = asyncio.Event()
    sibling_cancelled = asyncio.Event()

    async def sibling_connect():
        sibling_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            sibling_cancelled.set()
            raise

    async def failed_connect():
        await sibling_started.wait()
        raise RuntimeError("connect failed")

    with pytest.raises(RuntimeError, match="connect failed"):
        await connect_provider_pair(sibling_connect(), failed_connect())

    assert sibling_cancelled.is_set()


@pytest.mark.asyncio
async def test_static_audio_cache_reuses_template_but_not_dynamic_terminal_output():
    AudioCache.clear()
    config = _config()
    gateway = AgentVoiceGateway(FakeRegistry(uuid4(), FakeOrchestrator()))
    sent = []

    async def send_audio(audio):
        sent.append(audio)

    first = FakeCartesia(config)
    second = FakeCartesia(config)
    greeting = _speak("greeting-1", "system.training_greeting")
    await gateway._stream_speech(greeting, first, config, send_audio)
    await gateway._stream_speech(
        greeting.model_copy(update={"playback_id": "greeting-2"}),
        second,
        config,
        send_audio,
    )

    terminal = _speak("terminal-1", "terminal.simulated_agency_assignment")
    terminal = terminal.model_copy(
        update={"text": terminal.text.format(agencies="ambulance")}
    )
    await gateway._stream_speech(terminal, first, config, send_audio)
    await gateway._stream_speech(
        terminal.model_copy(update={"playback_id": "terminal-2"}),
        second,
        config,
        send_audio,
    )

    assert len(first.requests) == 2
    assert len(second.requests) == 1
    assert second.requests[0][1] == "terminal-2"
    assert sent[:2] == [b"audio:greeting-1", b"audio:greeting-1"]


def test_cache_key_rejects_personalized_or_modified_speech():
    greeting = _speak("greeting", "system.training_greeting")

    assert AgentVoiceGateway._cache_key(greeting, _config()) is not None
    assert (
        AgentVoiceGateway._cache_key(
            greeting.model_copy(update={"source": "generated"}), _config()
        )
        is None
    )
    assert (
        AgentVoiceGateway._cache_key(
            greeting.model_copy(update={"text": f"{greeting.text} Caller data"}),
            _config(),
        )
        is None
    )


@pytest.mark.asyncio
async def test_caller_stop_cancels_in_flight_synthesis_and_cleans_up():
    AudioCache.clear()
    incident_id = uuid4()
    orchestrator = FakeOrchestrator()
    websocket = FakeWebSocket()
    providers = {}

    def assembly_factory(config):
        providers["assembly"] = FakeAssemblyAI(config)
        return providers["assembly"]

    def cartesia_factory(config):
        providers["cartesia"] = FakeCartesia(config, block_first=True)
        return providers["cartesia"]

    gateway = AgentVoiceGateway(
        FakeRegistry(incident_id, orchestrator),
        config_factory=_config,
        assembly_factory=assembly_factory,
        cartesia_factory=cartesia_factory,
    )
    handle = asyncio.create_task(gateway.handle(websocket, incident_id))
    await websocket.wait_for_json("tts.started")

    websocket.put_json({"type": "caller.stop"})
    assert await websocket.wait_for_json("session.ended") == {
        "type": "session.ended",
        "reason": "caller_ended",
    }
    await asyncio.wait_for(handle, timeout=1)

    assert providers["assembly"].closed is True
    assert providers["cartesia"].closed is True
