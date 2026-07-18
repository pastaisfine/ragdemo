from types import SimpleNamespace

import pytest

import prewarm_voice_cache
from conversation.models import Language
from conversation.templates import get_template
from voice.audio_cache import AudioCache
from voice.config import VoiceProviderConfig


class FakeCartesia:
    instances = []

    def __init__(self, config):
        self.config = config
        self.requests = []
        self.connected = False
        self.closed = False
        self.instances.append(self)

    async def connect(self):
        self.connected = True

    async def synthesize(self, text, context_id, language):
        self.requests.append((text, context_id, language))
        yield SimpleNamespace(audio=f"pcm:{language.value}".encode())

    async def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_prewarm_caches_bilingual_static_templates_and_excludes_dynamic_terminal(
    tmp_path, monkeypatch, capsys
):
    AudioCache.clear()
    FakeCartesia.instances.clear()
    config = VoiceProviderConfig(
        assemblyai_api_key=None,
        cartesia_api_key="cartesia-secret",
        cartesia_voice_id="voice-secret",
    )
    cache = AudioCache(tmp_path)
    english = get_template("system.training_greeting", Language.ENGLISH)
    malay = get_template("system.training_greeting", Language.MALAY)
    terminal = get_template(
        "terminal.simulated_agency_assignment", Language.ENGLISH
    )
    monkeypatch.setattr(
        prewarm_voice_cache,
        "CRITICAL_TEMPLATES",
        {
            (english.template_id, english.language): english,
            (malay.template_id, malay.language): malay,
            (terminal.template_id, terminal.language): terminal,
        },
    )
    monkeypatch.setattr(
        prewarm_voice_cache.VoiceProviderConfig,
        "from_env",
        classmethod(lambda cls: config),
    )
    monkeypatch.setattr(
        prewarm_voice_cache.AudioCache,
        "from_env",
        classmethod(lambda cls: cache),
    )
    monkeypatch.setattr(
        prewarm_voice_cache, "CartesiaStreamingClient", FakeCartesia
    )

    assert await prewarm_voice_cache.prewarm() == 0

    client = FakeCartesia.instances[0]
    assert client.connected is True
    assert client.closed is True
    assert [request[2] for request in client.requests] == [
        Language.ENGLISH,
        Language.MALAY,
    ]
    assert len(list(tmp_path.glob("*.pcm"))) == 2
    output = capsys.readouterr().out
    assert "system.training_greeting/en" in output
    assert "system.training_greeting/ms" in output
    assert terminal.template_id not in output
    assert english.text not in output
    assert "cartesia-secret" not in output
    assert "voice-secret" not in output
