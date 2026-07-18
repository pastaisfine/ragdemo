from __future__ import annotations

import asyncio
import os
import re
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ConfigDict, Field

from conversation.models import IntakeField


DEFAULT_GEMINI_CHAT_MODEL = "gemini-3.5-flash"
DEFAULT_EXTRACTION_TIMEOUT_SECONDS = 2.0
_EXTRACTABLE_FIELDS = {
    IntakeField.CALLER_NAME,
    IntakeField.CALLBACK_NUMBER,
}
_NAME_PREFIX = re.compile(
    r"^(?:my name is|i am|i'm|this is|nama saya|saya)\s+(.+)$", re.IGNORECASE
)
_NAME_REJECT_WORDS = {
    "help",
    "emergency",
    "unknown",
    "nothing",
    "tak tahu",
    "tidak tahu",
}
_NUMBER_WORDS = {
    "zero": "0",
    "oh": "0",
    "kosong": "0",
    "sifar": "0",
    "one": "1",
    "satu": "1",
    "two": "2",
    "dua": "2",
    "three": "3",
    "tiga": "3",
    "four": "4",
    "empat": "4",
    "five": "5",
    "lima": "5",
    "six": "6",
    "enam": "6",
    "seven": "7",
    "tujuh": "7",
    "eight": "8",
    "lapan": "8",
    "nine": "9",
    "sembilan": "9",
}


class IntakeExtractionSource(str, Enum):
    GEMINI = "gemini"
    DETERMINISTIC = "deterministic"
    RAW = "raw"


class IntakeExtraction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    value: str | None
    source: IntakeExtractionSource


@runtime_checkable
class IntakeExtractionService(Protocol):
    async def extract(
        self, field: IntakeField, finalized_stt: str
    ) -> IntakeExtraction: ...


class DeterministicIntakeExtractionService:
    """Extract common direct answers without adding a provider round trip."""

    async def extract(
        self, field: IntakeField, finalized_stt: str
    ) -> IntakeExtraction:
        if field not in _EXTRACTABLE_FIELDS:
            raise ValueError(f"intake extraction is not allowed for {field.value}")
        text = finalized_stt
        value = self._extract_name(text) if field is IntakeField.CALLER_NAME else (
            self._extract_callback(text)
        )
        return IntakeExtraction(
            value=value,
            source=IntakeExtractionSource.DETERMINISTIC,
        )

    @staticmethod
    def _extract_name(text: str) -> str | None:
        stripped = text.strip()
        if not stripped:
            return None
        match = _NAME_PREFIX.fullmatch(stripped.rstrip(".?!,"))
        candidate = (match.group(1) if match else stripped).strip(" .?!,")
        lowered = candidate.lower()
        if any(word in lowered for word in _NAME_REJECT_WORDS):
            return None
        words = candidate.split()
        if not 1 <= len(words) <= 4 or len(candidate) > 80:
            return None
        if not all(re.fullmatch(r"[A-Za-z][A-Za-z'-]*", word) for word in words):
            return None
        return candidate if match else text

    @staticmethod
    def _extract_callback(text: str) -> str | None:
        if not text.strip():
            return None
        digit_groups = re.findall(r"\d+", text)
        if digit_groups:
            digits = "".join(digit_groups)
            return text if 3 <= len(digits) <= 15 else None
        spoken_digits = [
            _NUMBER_WORDS[token]
            for token in re.findall(r"[a-z]+", text.lower())
            if token in _NUMBER_WORDS
        ]
        digits = "".join(spoken_digits)
        return text if 3 <= len(digits) <= 15 else None


class _GeminiExtractionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = Field(
        description="The explicitly stated intake value only, or null when absent."
    )


class GeminiIntakeExtractionService:
    def __init__(
        self,
        *,
        model_name: str | None = None,
        timeout_seconds: float = DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
        fallback: IntakeExtractionService | None = None,
        structured_model: Any | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._model_name = model_name or os.getenv(
            "GEMINI_CHAT_MODEL", DEFAULT_GEMINI_CHAT_MODEL
        )
        self._timeout_seconds = timeout_seconds
        self._fallback = fallback or DeterministicIntakeExtractionService()
        self._structured_model = structured_model

    async def extract(
        self, field: IntakeField, finalized_stt: str
    ) -> IntakeExtraction:
        if field not in _EXTRACTABLE_FIELDS:
            raise ValueError(f"Gemini intake extraction is not allowed for {field.value}")

        deterministic = await self._fallback.extract(field, finalized_stt)
        if deterministic.value is not None:
            return deterministic

        for _ in range(2):
            try:
                payload = await asyncio.wait_for(
                    self._get_structured_model().ainvoke(
                        self._prompt(field, finalized_stt)
                    ),
                    timeout=self._timeout_seconds,
                )
                if not isinstance(payload, _GeminiExtractionPayload):
                    payload = _GeminiExtractionPayload.model_validate(payload)
                value = payload.value
                if value is not None and not value.strip():
                    value = None
                return IntakeExtraction(
                    value=value,
                    source=IntakeExtractionSource.GEMINI,
                )
            except Exception:
                pass

        return deterministic

    def _get_structured_model(self) -> Any:
        if self._structured_model is None:
            model = ChatGoogleGenerativeAI(
                model=self._model_name,
                google_api_key=os.getenv("GEMINI_API_KEY"),
                temperature=0,
                retries=0,
                request_timeout=self._timeout_seconds,
            )
            self._structured_model = model.with_structured_output(
                _GeminiExtractionPayload,
                method="json_schema",
            )
        return self._structured_model

    @staticmethod
    def _prompt(field: IntakeField, finalized_stt: str) -> list[tuple[str, str]]:
        if field is IntakeField.CALLER_NAME:
            instruction = (
                "Extract only the caller's explicitly stated name. Do not infer a name "
                "or include surrounding words. Return null when no caller name is stated."
            )
        else:
            instruction = (
                "Extract only the explicitly stated callback telephone number. Do not "
                "infer missing digits or include surrounding words. Return null when no "
                "callback number is stated."
            )
        return [
            (
                "system",
                "You extract one emergency-call intake value from finalized speech-to-text. "
                "Return only the provided structured schema; never produce conversational "
                "speech or advice. "
                + instruction,
            ),
            ("human", finalized_stt),
        ]
