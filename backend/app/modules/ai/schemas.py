from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AssistantLocale = Literal[
    "en", "pcm", "ha", "yo", "ig", "fr", "zh-Hans", "zh-Hant", "ar", "sw", "es", "pt", "hi"
]


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)
    business_id: str | None = Field(default=None, min_length=1, max_length=64)
    language: AssistantLocale | None = None


class UITranslationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_locale: Literal["pcm", "ha", "yo", "ig", "fr", "zh-Hans", "zh-Hant", "ar", "sw", "es", "pt", "hi"]
    texts: dict[str, str] = Field(min_length=1, max_length=80)

    @field_validator("texts")
    @classmethod
    def validate_ui_catalog(cls, texts: dict[str, str]) -> dict[str, str]:
        if any(not key or len(key) > 100 or len(value) > 800 for key, value in texts.items()):
            raise ValueError("Translation keys or values exceed their allowed length.")
        if sum(len(value) for value in texts.values()) > 8000:
            raise ValueError("Translation batch exceeds the allowed total length.")
        return texts


#: `userLanguage` arrives from a phone, so both spellings are accepted: the display names the app shows and
#: the BCP-47 codes it stores. Anything else is refused rather than passed to a model as a free-text word —
#: "Reply in {anything}" is an instruction the caller would otherwise get to write into the system prompt.
CHAT_LANGUAGES = {
    "en": "English", "english": "English", "eng": "English",
    "pcm": "Pidgin", "pidgin": "Pidgin", "naija": "Pidgin", "wewe": "Pidgin",
    "ig": "Igbo", "igbo": "Igbo", "ibo": "Igbo",
    "yo": "Yoruba", "yoruba": "Yoruba", "yor": "Yoruba",
    "ha": "Hausa", "hausa": "Hausa", "hau": "Hausa",
    "fr": "French", "french": "French",
    "sw": "Swahili", "swahili": "Swahili",
    "es": "Spanish", "spanish": "Spanish",
    "pt": "Portuguese", "portuguese": "Portuguese",
    "hi": "Hindi", "hindi": "Hindi",
    "ar": "Arabic", "arabic": "Arabic",
    "zh-hans": "Chinese", "chinese": "Chinese", "zh": "Chinese",
    "zh-hant": "Chinese",
}


def normalise_chat_language(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return "English"
    key = value.strip().lower().replace("_", "-")
    if key in CHAT_LANGUAGES:
        return CHAT_LANGUAGES[key]
    base = key.split("-")[0]
    if base in CHAT_LANGUAGES:
        return CHAT_LANGUAGES[base]
    raise ValueError(f"Unsupported language: {value!r}.")


class ChatAskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    user_language: str = Field(default="English", min_length=2, max_length=24)
    #: A city or state, so "rice near me" means the shopper's market and not the whole country.
    region: str | None = Field(default=None, max_length=80)
    client_reference: str | None = Field(default=None, max_length=64)

    @field_validator("user_language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        return normalise_chat_language(value)

    @field_validator("message", "region", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ChatOut(BaseModel):
    answer: str
    language: str
    provider: str | None = None
    model: str | None = None
    #: True when the reply came from the 3-minute public cache rather than from a provider.
    cached: bool = False
    #: True when the answer was built on this caller's own orders or shop figures. Reported so the app can
    #: avoid rendering it on a shared screen, and so the cache can be audited.
    includes_private: bool = False
    latency_ms: int | None = None


class AssistantSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assistant_name: str = Field(min_length=1, max_length=32)
    language: AssistantLocale

    @field_validator("assistant_name", mode="before")
    @classmethod
    def trim_assistant_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class AssistantConsentOut(BaseModel):
    granted: bool
    version: str
    decided_at: datetime


class AssistantSettingsOut(BaseModel):
    enabled: bool
    assistant_name: str | None
    language: AssistantLocale | None
    setup_complete: bool
    consent: AssistantConsentOut | None
