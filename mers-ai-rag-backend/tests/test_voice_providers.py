import base64
import json
from urllib.parse import parse_qs, urlparse

import pytest

from conversation.models import Language
from voice.config import VoiceProviderConfig
from voice.providers.assemblyai import (
    EMERGENCY_KEYTERMS,
    AssemblyAIStreamingClient,
)
from voice.providers.cartesia import CartesiaStreamingClient
from voice.session_manager import GREETING


class FakeProviderSocket:
    def __init__(self, messages: list[str]) -> None:
        self.messages = messages
        self.sent = []
        self.closed = False

    def __aiter__(self):
        return self._messages()

    async def _messages(self):
        for message in self.messages:
            yield message

    async def send(self, payload) -> None:
        self.sent.append(payload)

    async def close(self) -> None:
        self.closed = True


def _config() -> VoiceProviderConfig:
    return VoiceProviderConfig(
        assemblyai_api_key="assembly-secret",
        cartesia_api_key="cartesia-secret",
        cartesia_voice_id="voice-id",
    )


@pytest.mark.asyncio
async def test_assemblyai_adapter_builds_expected_request_and_maps_turns(monkeypatch):
    socket = FakeProviderSocket(
        [
            json.dumps({"type": "Begin"}),
            json.dumps(
                {
                    "type": "Turn",
                    "turn_order": 7,
                    "end_of_turn": False,
                    "transcript": "My father collapsed",
                }
            ),
            json.dumps(
                {
                    "type": "Turn",
                    "turn_order": 7,
                    "end_of_turn": True,
                    "transcript": "My father collapsed and is not breathing.",
                }
            ),
            json.dumps({"type": "Termination"}),
        ]
    )
    connection = {}

    async def fake_connect(url, **kwargs):
        connection.update(url=url, kwargs=kwargs)
        return socket

    monkeypatch.setattr(
        "voice.providers.assemblyai.websockets.connect", fake_connect
    )
    client = AssemblyAIStreamingClient(_config())

    await client.connect(Language.ENGLISH)
    await client.send_audio(b"\x01\x02")
    events = [event async for event in client.receive_events()]
    await client.close()

    query = parse_qs(urlparse(connection["url"]).query)
    assert connection["kwargs"]["additional_headers"] == {
        "Authorization": "assembly-secret"
    }
    assert query["speech_model"] == ["universal-3-5-pro"]
    assert query["sample_rate"] == ["16000"]
    assert query["encoding"] == ["pcm_s16le"]
    assert json.loads(query["language_codes"][0]) == ["en"]
    assert query["mode"] == ["balanced"]
    assert query["min_turn_silence"] == ["400"]
    assert query["max_turn_silence"] == ["1000"]
    assert query["agent_context"] == [GREETING]
    assert json.loads(query["keyterms_prompt"][0]) == list(EMERGENCY_KEYTERMS)
    assert [(event.type, event.turn_id) for event in events] == [
        ("connected", None),
        ("partial", "assemblyai-7"),
        ("final", "assemblyai-7"),
        ("terminated", None),
    ]
    assert socket.sent == [b"\x01\x02", json.dumps({"type": "Terminate"})]
    assert socket.closed is True


@pytest.mark.asyncio
async def test_assemblyai_adapter_sends_selected_malay_language(monkeypatch):
    socket = FakeProviderSocket([])
    connection = {}

    async def fake_connect(url, **kwargs):
        connection.update(url=url, kwargs=kwargs)
        return socket

    monkeypatch.setattr("voice.providers.assemblyai.websockets.connect", fake_connect)
    client = AssemblyAIStreamingClient(_config())
    await client.connect(Language.MALAY)
    await client.close()

    query = parse_qs(urlparse(connection["url"]).query)
    assert json.loads(query["language_codes"][0]) == ["ms"]


@pytest.mark.asyncio
async def test_assemblyai_location_stage_removes_emergency_bias(monkeypatch):
    socket = FakeProviderSocket([])

    async def fake_connect(url, **kwargs):
        del url, kwargs
        return socket

    monkeypatch.setattr("voice.providers.assemblyai.websockets.connect", fake_connect)
    client = AssemblyAIStreamingClient(_config())
    await client.connect(Language.ENGLISH)
    await client.update_configuration(
        expected_input="exact_location",
        agent_context="What is the exact location of the emergency?",
    )

    update = json.loads(socket.sent[-1])
    assert update["type"] == "UpdateConfiguration"
    assert update["keyterms_prompt"] == []
    assert "Malaysian place name" in update["prompt"]
    assert update["min_turn_silence"] == 400
    assert update["max_turn_silence"] == 1000


@pytest.mark.asyncio
async def test_cartesia_adapter_streams_pcm_and_uses_low_latency_settings(monkeypatch):
    audio = b"\x00\x01\x02\x03"
    socket = FakeProviderSocket(
        [
            json.dumps(
                {
                    "type": "chunk",
                    "context_id": "greeting-session",
                    "data": base64.b64encode(audio).decode(),
                    "done": False,
                }
            ),
            json.dumps(
                {
                    "type": "done",
                    "context_id": "greeting-session",
                    "done": True,
                }
            ),
        ]
    )
    connection = {}

    async def fake_connect(url, **kwargs):
        connection.update(url=url, kwargs=kwargs)
        return socket

    monkeypatch.setattr("voice.providers.cartesia.websockets.connect", fake_connect)
    client = CartesiaStreamingClient(_config())

    await client.connect()
    chunks = [
        chunk
        async for chunk in client.synthesize(GREETING, "greeting-session")
    ]
    await client.close()

    request = json.loads(socket.sent[0])
    assert connection["url"].endswith("cartesia_version=2026-03-01")
    assert connection["kwargs"]["additional_headers"] == {
        "X-API-Key": "cartesia-secret"
    }
    assert request == {
        "model_id": "sonic-3.5",
        "transcript": GREETING,
        "voice": {"mode": "id", "id": "voice-id"},
        "output_format": {
            "container": "raw",
            "encoding": "pcm_s16le",
            "sample_rate": 24000,
        },
        "language": "en",
        "context_id": "greeting-session",
        "continue": False,
        "max_buffer_delay_ms": 0,
        "generation_config": {"emotion": "calm", "speed": 1.5},
    }
    assert len(chunks) == 1
    assert chunks[0].audio == audio
    assert chunks[0].first_audio_ms is not None
    assert socket.closed is True


@pytest.mark.asyncio
async def test_cartesia_adapter_sends_requested_malay_language(monkeypatch):
    socket = FakeProviderSocket(
        [json.dumps({"type": "done", "context_id": "malay", "done": True})]
    )

    async def fake_connect(url, **kwargs):
        del url, kwargs
        return socket

    monkeypatch.setattr("voice.providers.cartesia.websockets.connect", fake_connect)
    client = CartesiaStreamingClient(_config())

    await client.connect()
    chunks = [
        chunk
        async for chunk in client.synthesize(
            "Apakah kecemasan utama?", "malay", language=Language.MALAY
        )
    ]
    await client.close()

    assert chunks == []
    assert json.loads(socket.sent[0])["language"] == "ms"
