import hashlib
import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from string import Formatter
from typing import ClassVar

from conversation.models import Language
from conversation.templates import CriticalTemplate


_DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")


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
    """Return whether a template can never contain per-call speech data."""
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
    """Memory-fronted, optionally disk-backed cache for immutable raw PCM."""

    _entries: ClassVar[
        dict[tuple[Path | None, AudioCacheKey], tuple[bytes, ...]]
    ] = {}

    def __init__(self, directory: str | os.PathLike[str] | None = None) -> None:
        self._directory: Path | None = None
        if directory is not None:
            value = os.fspath(directory).strip()
            if value:
                cache_dir = Path(value).expanduser()
                cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                self._directory = cache_dir.resolve(strict=True)

    @classmethod
    def from_env(cls) -> "AudioCache":
        configured = os.getenv("VOICE_AUDIO_CACHE_DIR")
        if configured is None:
            configured = ".voice_cache"
        return cls(configured or None)

    @property
    def disk_enabled(self) -> bool:
        return self._directory is not None

    def get(self, key: AudioCacheKey) -> tuple[bytes, ...] | None:
        memory_key = (self._directory, key)
        cached = self._entries.get(memory_key)
        if cached is not None:
            return cached
        if self._directory is None:
            return None

        audio = self._read_digest(key.digest())
        if not audio:
            return None
        chunks = (audio,)
        self._entries.setdefault(memory_key, chunks)
        return self._entries[memory_key]

    def put(self, key: AudioCacheKey, chunks: tuple[bytes, ...]) -> bool:
        audio = b"".join(chunk for chunk in chunks if chunk)
        if not audio:
            return False

        memory_key = (self._directory, key)
        normalized = (audio,)
        if self._directory is not None:
            digest = key.digest()
            if not self._write_once(digest, audio):
                existing = self._read_digest(digest)
                if not existing:
                    return False
                normalized = (existing,)
        self._entries.setdefault(memory_key, normalized)
        return True

    @staticmethod
    def _filename_for_digest(digest: str) -> str:
        if not _DIGEST_PATTERN.fullmatch(digest):
            raise ValueError("Invalid audio cache digest")
        return f"{digest}.pcm"

    def _path_for_digest(self, digest: str) -> Path:
        if self._directory is None:
            raise RuntimeError("Disk cache is disabled")
        return self._directory / self._filename_for_digest(digest)

    def _read_digest(self, digest: str) -> bytes | None:
        if self._directory is None:
            raise RuntimeError("Disk cache is disabled")
        path = self._path_for_digest(digest)
        try:
            before = path.lstat()
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(before.st_mode):
            raise ValueError("Audio cache files must not be symbolic links")
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Audio cache entries must be regular files")

        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            descriptor = os.open(path, flags)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if path.is_symlink():
                raise ValueError("Audio cache files must not be symbolic links") from exc
            raise

        try:
            after = os.fstat(descriptor)
            if not stat.S_ISREG(after.st_mode):
                raise ValueError("Audio cache entries must be regular files")
            if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
                raise ValueError("Audio cache entry changed while it was opened")
            with os.fdopen(descriptor, "rb") as handle:
                descriptor = -1
                return handle.read()
        finally:
            if descriptor >= 0:
                os.close(descriptor)

    def _write_once(self, digest: str, audio: bytes) -> bool:
        if self._directory is None:
            raise RuntimeError("Disk cache is disabled")
        destination = self._path_for_digest(digest)
        descriptor, temporary_name = tempfile.mkstemp(
            dir=self._directory, prefix=".tmp-", suffix=".pcm"
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(audio)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(
                    temporary,
                    destination,
                    follow_symlinks=False,
                )
            except FileExistsError:
                return False
            return True
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            temporary.unlink(missing_ok=True)

    @classmethod
    def clear(cls) -> None:
        cls._entries.clear()
