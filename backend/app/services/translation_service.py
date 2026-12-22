from dataclasses import dataclass
from typing import Optional, Protocol

from app.core.config import get_settings

SUPPORTED_EXPLANATION_LANGUAGES = ("en", "kn", "hi")

_LANGUAGE_INPUT_MAP = {
    "en": "en",
    "english": "en",
    "kn": "kn",
    "kannada": "kn",
    "hi": "hi",
    "hindi": "hi",
}

# Explicit localized notices emitted when a dynamic external translation provider is unavailable.
# Never silently pretends English text is Kannada or Hindi.
_FALLBACK_NOTICE: dict[str, str] = {
    "en": "Standard English medical terminology used.",
    "kn": (
        "[ಕನ್ನಡ ಅನುವಾದ ಸೂಚನೆ: ಈ ನಿರ್ದಿಷ್ಟ ಪದ/ಟಿಪ್ಪಣಿಗೆ ಪರಿಶೀಲಿಸಿದ ಕನ್ನಡ ಅನುವಾದ ಅಥವಾ ಬಾಹ್ಯ ಅನುವಾದ ಸೇವೆ ಲಭ್ಯವಿಲ್ಲದ ಕಾರಣ "
        "ಮೂಲ ಇಂಗ್ಲಿಷ್ ಪದವನ್ನು ಸ್ಪಷ್ಟತೆಗಾಗಿ ತೋರಿಸಲಾಗಿದೆ — "
    ),
    "hi": (
        "[हिंदी अनुवाद सूचना: इस विशेष शब्द/टिप्पणी के लिए समीक्षा किया गया हिंदी अनुवाद या बाहरी अनुवाद सेवा उपलब्ध न होने के कारण "
        "सटीकता के लिए मूल अंग्रेजी विवरण दिखाया गया है — "
    ),
}


def normalize_explanation_language(raw_language: Optional[str]) -> str:
    if raw_language is None or not raw_language.strip():
        return "en"
    key = raw_language.strip().lower()
    if key not in _LANGUAGE_INPUT_MAP:
        raise ValueError("Unsupported language. Supported languages: 'en' (English), 'kn' (Kannada), 'hi' (Hindi).")
    return _LANGUAGE_INPUT_MAP[key]


@dataclass(frozen=True)
class TranslationOutcome:
    text: str
    target_language: str
    provider_used: str  # curated_local | external_provider | fallback_unavailable
    fallback_used: bool
    warning: Optional[str] = None


class TranslationProvider(Protocol):
    """Replaceable translation provider interface for dynamic non-curated strings."""

    provider_name: str

    def translate(self, text: str, *, source_lang: str, target_lang: str) -> str:
        ...


class CuratedOfflineTranslationProvider:
    """Default local provider requiring zero external network calls or data sharing."""

    provider_name = "curated"

    def translate(self, text: str, *, source_lang: str, target_lang: str) -> str:
        if source_lang == target_lang:
            return text
        raise RuntimeError("Curated local provider translates only reviewed knowledge-base & template entries.")


class ConfiguredExternalTranslationProvider:
    """
    Replaceable HTTP translation provider gated strictly by ALLOW_EXTERNAL_TRANSLATION=True
    and environment credentials (never hardcoded). Sends only de-identified generic terminology,
    never PII or patient report payloads.
    """

    provider_name = "external_http"

    def __init__(self, *, api_url: str, api_key: str) -> None:
        self.api_url = api_url
        self.api_key = api_key

    def translate(self, text: str, *, source_lang: str, target_lang: str) -> str:
        if not self.api_url or not self.api_key:
            raise RuntimeError("External translation credentials are not configured.")
        import json as _json
        import urllib.request

        req = urllib.request.Request(
            self.api_url,
            data=_json.dumps({"q": text, "source": source_lang, "target": target_lang}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:  # nosec B310
            payload = _json.loads(resp.read().decode("utf-8"))
        translated = str(payload.get("translatedText") or "").strip()
        if not translated:
            raise RuntimeError("Empty translation response returned by external provider.")
        return translated


def get_active_translation_provider(
    *,
    allow_external_translation: bool = False,
) -> TranslationProvider:
    settings = get_settings()
    if (
        settings.TRANSLATION_PROVIDER == "external_http"
        and settings.ALLOW_EXTERNAL_TRANSLATION
        and allow_external_translation
        and settings.TRANSLATION_API_URL.strip()
        and settings.TRANSLATION_API_KEY.strip()
    ):
        return ConfiguredExternalTranslationProvider(
            api_url=settings.TRANSLATION_API_URL.strip(),
            api_key=settings.TRANSLATION_API_KEY.strip(),
        )
    return CuratedOfflineTranslationProvider()


def translate_dynamic_snippet(
    english_text: str,
    *,
    target_language: str,
    allow_external_translation: bool = False,
    provider_override: Optional[TranslationProvider] = None,
) -> TranslationOutcome:
    """
    Translate non-curated dynamic text via a replaceable provider when explicitly authorized.
    If unavailable or failed, returns an explicit target-language fallback notice rather than
    silently returning English disguised as Kannada or Hindi.
    """
    if target_language == "en":
        return TranslationOutcome(
            text=english_text,
            target_language="en",
            provider_used="curated_local",
            fallback_used=False,
        )

    provider = provider_override or get_active_translation_provider(
        allow_external_translation=allow_external_translation
    )
    try:
        translated = provider.translate(english_text, source_lang="en", target_lang=target_language)
        return TranslationOutcome(
            text=translated,
            target_language=target_language,
            provider_used=provider.provider_name,
            fallback_used=False,
        )
    except Exception:
        prefix = _FALLBACK_NOTICE[target_language]
        return TranslationOutcome(
            text=f"{prefix}{english_text}]",
            target_language=target_language,
            provider_used="fallback_unavailable",
            fallback_used=True,
            warning=(
                f"Dynamic translation to '{target_language}' is unavailable; explicit untranslated notice shown."
            ),
        )
