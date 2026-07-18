from conversation.models import Language

CacheKey = tuple[str, str, str, str, str, str]


def build_cache_key(
    template: str,
    version: str,
    language: Language | str,
    voice: str,
    model: str,
    format: str,
) -> CacheKey:
    """Build a provider-independent TTS cache key without performing I/O."""
    language_value = language.value if isinstance(language, Language) else language
    return (template, version, language_value, voice, model, format)
