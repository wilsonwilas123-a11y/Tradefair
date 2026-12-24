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
