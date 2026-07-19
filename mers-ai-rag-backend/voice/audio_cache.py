import hashlib
import json
import os
from collections import OrderedDict
from dataclasses import dataclass
from string import Formatter
from typing import ClassVar

from conversation.models import Language
from conversation.templates import CriticalTemplate

DEFAULT_MAX_CACHE_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class AudioCacheKey:
    template: str
    version: str
    language: Language
    voice: str
    model: str
    format: str
    speed: float

    def digest(self) -> str:
        payload = json.dumps(
            {
                "template": self.template,
                "version": self.version,
                "language": self.language.value,
                "voice": self.voice,
                "model": self.model,
                "format": self.format,
                "speed": self.speed,
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


def is_immutable_cache_template(template: CriticalTemplate) -> bool:
    if template.terminal:
        return False
    try:
        return not any(
            field_name is not None
            for _, field_name, _, _ in Formatter().parse(template.text)
        )
    except ValueError:
        return False


class AudioCache:
    """Process-wide, memory-only LRU cache for immutable raw PCM chunks."""

    _entries: ClassVar[
        OrderedDict[AudioCacheKey, tuple[bytes, ...]]
    ] = OrderedDict()
    _total_bytes: ClassVar[int] = 0

    def __init__(
        self,
        directory: str | os.PathLike[str] | None = None,
        *,
        max_bytes: int = DEFAULT_MAX_CACHE_BYTES,
    ) -> None:
        del directory
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self._max_bytes = max_bytes

    @classmethod
    def from_env(cls) -> "AudioCache":
        max_bytes = int(
            os.getenv("VOICE_AUDIO_CACHE_MAX_BYTES", str(DEFAULT_MAX_CACHE_BYTES))
        )
        return cls(max_bytes=max_bytes)

    @property
    def disk_enabled(self) -> bool:
        return False

    @property
    def size_bytes(self) -> int:
        return self._total_bytes

    def get(self, key: AudioCacheKey) -> tuple[bytes, ...] | None:
        cached = self._entries.get(key)
        if cached is None:
            return None
        self._entries.move_to_end(key)
        return cached

    def put(self, key: AudioCacheKey, chunks: tuple[bytes, ...]) -> bool:
        normalized = tuple(bytes(chunk) for chunk in chunks if chunk)
        size = sum(len(chunk) for chunk in normalized)
        if not normalized or size > self._max_bytes:
            return False

        existing = self._entries.pop(key, None)
        if existing is not None:
            self.__class__._total_bytes -= sum(len(chunk) for chunk in existing)
        self._entries[key] = normalized
        self.__class__._total_bytes += size
        while self._entries and self._total_bytes > self._max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self.__class__._total_bytes -= sum(len(chunk) for chunk in evicted)
        return True

    @classmethod
    def clear(cls) -> None:
        cls._entries.clear()
        cls._total_bytes = 0
