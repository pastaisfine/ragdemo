from typing import Mapping, Protocol, runtime_checkable

from conversation.models import GeneratedSpeech, Language
from conversation.templates import CriticalTemplate, get_template


@runtime_checkable
class WordingService(Protocol):
    async def render(
        self,
        template: CriticalTemplate,
        *,
        values: Mapping[str, str],
    ) -> GeneratedSpeech: ...


class DeterministicWordingService:
    async def render(
        self,
        template: CriticalTemplate,
        *,
        values: Mapping[str, str],
    ) -> GeneratedSpeech:
        return template.render(**values)

    async def render_template(
        self,
        template_id: str,
        language: Language,
        *,
        values: Mapping[str, str] | None = None,
    ) -> GeneratedSpeech:
        return await self.render(
            get_template(template_id, language), values=values or {}
        )
