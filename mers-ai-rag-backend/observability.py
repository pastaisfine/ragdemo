import json
import logging
import re
import time
from typing import Any


logger = logging.getLogger("mers_ai_rag")


class _SecretFilter(logging.Filter):
    _query_secret = re.compile(r"([?&](?:ticket|token)=)[^&\s\"']+", re.IGNORECASE)
    _bearer = re.compile(r"(Bearer\s+)[A-Za-z0-9._~-]+", re.IGNORECASE)

    @classmethod
    def _redact(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        value = cls._query_secret.sub(r"\1[REDACTED]", value)
        return cls._bearer.sub(r"\1[REDACTED]", value)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._redact(value) for value in record.args)
        elif isinstance(record.args, dict):
            record.args = {
                key: self._redact(value) for key, value in record.args.items()
            }
        return True


def install_secret_log_filter() -> None:
    secret_filter = _SecretFilter()
    for name in ("mers_ai_rag", "uvicorn.access", "uvicorn.error"):
        logging.getLogger(name).addFilter(secret_filter)
    for handler in logging.getLogger().handlers:
        handler.addFilter(secret_filter)


def log_event(event: str, **fields: Any) -> None:
    """Emit one machine-readable event without including raw transcript data."""
    payload = {"event": event, **fields}
    logger.info(json.dumps(payload, default=str, separators=(",", ":")))


class Timer:
    def __init__(self) -> None:
        self.started_at = time.perf_counter()

    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self.started_at) * 1000, 2)
