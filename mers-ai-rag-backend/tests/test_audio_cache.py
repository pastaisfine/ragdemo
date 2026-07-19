from dataclasses import replace

import pytest

from conversation.models import Language, SpeechAct
from conversation.templates import (
    CriticalTemplate,
    ReviewStatus,
    TemplateMetadata,
    get_template,
)
from voice.audio_cache import AudioCache, AudioCacheKey, is_immutable_cache_template


def _key(template: str = "system.training_greeting") -> AudioCacheKey:
    return AudioCacheKey(
        template=template,
        version="1.0.0",
        language=Language.ENGLISH,
        voice="voice-id",
        model="sonic-3.5",
        format="raw/pcm_s16le/24000",
        speed=1.5,
    )


def _template(*, text: str, terminal: bool = False) -> CriticalTemplate:
    return CriticalTemplate(
        template_id="test.template",
        version="1.0.0",
        language=Language.ENGLISH,
        act=SpeechAct.ACTION,
        text=text,
        terminal=terminal,
        metadata=TemplateMetadata(
            review_status=ReviewStatus.PROTOTYPE_APPROVED,
            prototype_review_required=False,
        ),
    )


def test_memory_cache_is_shared_and_preserves_chunk_boundaries():
    AudioCache.clear()
    first = AudioCache(max_bytes=1024)
    assert first.put(_key(), (b"first-", b"second")) is True

    second = AudioCache(max_bytes=1024)
    assert second.get(_key()) == (b"first-", b"second")
    assert second.disk_enabled is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("template", "system.wait_for_rag"),
        ("version", "2.0.0"),
        ("language", Language.MALAY),
        ("voice", "other-voice"),
        ("model", "other-model"),
        ("format", "raw/pcm_s16le/16000"),
    ],
)
def test_every_key_field_invalidates_memory_entry(field, value):
    AudioCache.clear()
    cache = AudioCache(max_bytes=1024)
    cache.put(_key(), (b"pcm",))
    assert cache.get(replace(_key(), **{field: value})) is None


def test_lru_evicts_oldest_entry_at_memory_limit():
    AudioCache.clear()
    cache = AudioCache(max_bytes=8)
    cache.put(_key("first"), (b"1111",))
    cache.put(_key("second"), (b"2222",))
    assert cache.get(_key("first")) == (b"1111",)

    cache.put(_key("third"), (b"3333",))
    assert cache.get(_key("second")) is None
    assert cache.get(_key("first")) == (b"1111",)
    assert cache.get(_key("third")) == (b"3333",)
    assert cache.size_bytes == 8


def test_oversized_entry_is_not_cached():
    AudioCache.clear()
    cache = AudioCache(max_bytes=3)
    assert cache.put(_key(), (b"four",)) is False
    assert cache.get(_key()) is None


def test_environment_factory_uses_64mb_default(monkeypatch):
    AudioCache.clear()
    monkeypatch.delenv("VOICE_AUDIO_CACHE_MAX_BYTES", raising=False)
    cache = AudioCache.from_env()
    assert cache.disk_enabled is False
    assert cache.put(_key(), (b"pcm",)) is True


def test_environment_factory_accepts_memory_limit(monkeypatch):
    AudioCache.clear()
    monkeypatch.setenv("VOICE_AUDIO_CACHE_MAX_BYTES", "4")
    cache = AudioCache.from_env()
    assert cache.put(_key(), (b"1234",)) is True
    assert cache.put(_key("other"), (b"5",)) is True
    assert cache.get(_key()) is None


def test_dynamic_and_terminal_templates_are_excluded():
    immutable = get_template("system.training_greeting", Language.ENGLISH)
    assert is_immutable_cache_template(immutable) is True
    assert is_immutable_cache_template(_template(text="Hello {name}")) is False
    assert is_immutable_cache_template(_template(text="Goodbye", terminal=True)) is False
