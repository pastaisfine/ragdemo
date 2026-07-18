import asyncio

from conversation.models import Language
from conversation.templates import CRITICAL_TEMPLATES, CriticalTemplate
from voice.audio_cache import AudioCache, AudioCacheKey, is_immutable_cache_template
from voice.config import VoiceProviderConfig
from voice.providers.cartesia import CartesiaStreamingClient


def _cache_key(template, config: VoiceProviderConfig) -> AudioCacheKey:
    return AudioCacheKey(
        template=template.template_id,
        version=template.version,
        language=template.language,
        voice=config.cartesia_voice_id or "",
        model=config.cartesia_model,
        format=f"raw/pcm_s16le/{config.output_sample_rate}",
    )


def _eligible_templates() -> tuple[CriticalTemplate, ...]:
    supported_languages = {Language.ENGLISH, Language.MALAY}
    return tuple(
        sorted(
            (
                template
                for template in CRITICAL_TEMPLATES.values()
                if template.language in supported_languages
                and is_immutable_cache_template(template)
            ),
            key=lambda template: (template.template_id, template.language.value),
        )
    )


async def prewarm() -> int:
    config = VoiceProviderConfig.from_env()
    missing = [
        name
        for name, value in (
            ("CARTESIA_API_KEY", config.cartesia_api_key),
            ("CARTESIA_VOICE_ID", config.cartesia_voice_id),
        )
        if not value
    ]
    if missing:
        print(f"missing_configuration_count={len(missing)}")
        return 1

    cache = AudioCache.from_env()
    if not cache.disk_enabled:
        print("disk_cache_disabled=1")
        return 1

    eligible = _eligible_templates()
    entries = [(template, _cache_key(template, config)) for template in eligible]
    pending = [(template, key) for template, key in entries if cache.get(key) is None]
    existing = len(eligible) - len(pending)
    cached = 0

    if pending:
        client = CartesiaStreamingClient(config)
        await client.connect()
        try:
            for index, (template, key) in enumerate(pending, start=1):
                chunks = [
                    chunk.audio
                    async for chunk in client.synthesize(
                        template.text,
                        f"prewarm-{index}",
                        language=template.language,
                    )
                    if chunk.audio
                ]
                if cache.put(key, tuple(chunks)):
                    cached += 1
                    print(f"cached={template.template_id}/{template.language.value}")
        finally:
            await client.close()

    print(f"eligible_count={len(eligible)}")
    print(f"existing_count={existing}")
    print(f"cached_count={cached}")
    return 0 if cached + existing == len(eligible) else 1


def main() -> int:
    try:
        return asyncio.run(prewarm())
    except Exception:
        print("failed_count=1")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
