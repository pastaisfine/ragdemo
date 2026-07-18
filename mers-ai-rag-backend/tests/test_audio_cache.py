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


def _key() -> AudioCacheKey:
    return AudioCacheKey(
        template="system.training_greeting",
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


def test_disk_cache_persists_across_instances(tmp_path):
    AudioCache.clear()
    first = AudioCache(tmp_path)
    assert first.put(_key(), (b"first-", b"second")) is True

    AudioCache.clear()
    second = AudioCache(tmp_path)

    assert second.get(_key()) == (b"first-second",)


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
def test_every_key_field_invalidates_disk_entry(tmp_path, field, value):
    AudioCache.clear()
    cache = AudioCache(tmp_path)
    cache.put(_key(), (b"pcm",))

    AudioCache.clear()

    assert cache.get(replace(_key(), **{field: value})) is None


def test_digest_paths_cannot_include_key_path_traversal(tmp_path):
    cache = AudioCache(tmp_path)
    malicious = replace(
        _key(),
        template="../../outside",
        voice="../voice",
        format="../../raw",
    )

    cache.put(malicious, (b"pcm",))
    files = list(tmp_path.iterdir())

    assert len(files) == 1
    assert files[0].parent == tmp_path
    assert files[0].name == f"{malicious.digest()}.pcm"
    assert ".." not in files[0].name
    with pytest.raises(ValueError, match="Invalid audio cache digest"):
        cache._path_for_digest("../escape")


def test_failed_atomic_publish_leaves_no_partial_file(tmp_path, monkeypatch):
    cache = AudioCache(tmp_path)

    def fail_link(source, destination, **kwargs):
        del source, destination, kwargs
        raise OSError("publish failed")

    monkeypatch.setattr("voice.audio_cache.os.link", fail_link)

    with pytest.raises(OSError, match="publish failed"):
        cache.put(_key(), (b"pcm",))

    assert list(tmp_path.iterdir()) == []


def test_disk_cache_refuses_symlinks_and_non_regular_entries(tmp_path):
    cache = AudioCache(tmp_path)
    destination = tmp_path / f"{_key().digest()}.pcm"
    outside = tmp_path.parent / "outside.pcm"
    outside.write_bytes(b"outside")
    try:
        destination.symlink_to(outside)
    except OSError:
        pytest.skip("Creating symlinks is not available on this platform")

    with pytest.raises(ValueError, match="symbolic links"):
        cache.get(_key())

    destination.unlink()
    destination.mkdir()
    with pytest.raises(ValueError, match="regular files"):
        cache.get(_key())


def test_disk_entries_are_immutable(tmp_path):
    AudioCache.clear()
    cache = AudioCache(tmp_path)
    cache.put(_key(), (b"original",))
    AudioCache.clear()

    cache.put(_key(), (b"replacement",))

    assert cache.get(_key()) == (b"original",)

    AudioCache.clear()

    assert AudioCache(tmp_path).get(_key()) == (b"original",)


def test_environment_factory_uses_configured_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE_AUDIO_CACHE_DIR", str(tmp_path))

    cache = AudioCache.from_env()

    assert cache.disk_enabled is True
    assert cache.put(_key(), (b"pcm",)) is True
    assert list(tmp_path.glob("*.pcm"))


def test_environment_factory_defaults_to_voice_cache(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VOICE_AUDIO_CACHE_DIR", raising=False)

    cache = AudioCache.from_env()

    assert cache.put(_key(), (b"pcm",)) is True
    assert list((tmp_path / ".voice_cache").glob("*.pcm"))


def test_dynamic_and_terminal_templates_are_excluded():
    immutable = get_template("system.training_greeting", Language.ENGLISH)

    assert is_immutable_cache_template(immutable) is True
    assert is_immutable_cache_template(_template(text="Hello {name}")) is False
    assert is_immutable_cache_template(_template(text="Goodbye", terminal=True)) is False
