"""Presets of the services for speech to text."""

from dataclasses import dataclass
from typing import Literal

from jl_teacher.llm.providers import PROVIDERS, ProviderId
from jl_teacher.urls import GEMINI_HOST

SpeechServiceId = Literal["gemini", "openai"]
SpeechChoice = Literal["gemini", "openai", "off"]


@dataclass(frozen=True)
class SpeechService:
    """A preset. The address and the model can be changed."""

    label: str
    base_url: str
    model: str
    key_page: str
    note: str


SPEECH_SERVICES: dict[SpeechServiceId, SpeechService] = {
    "gemini": SpeechService(
        label="Gemini Transcribe",
        base_url=f"https://{GEMINI_HOST}/v1beta/",
        model="gemini-transcribe-1",
        key_page=PROVIDERS["gemini"].key_page,
        note="Keeps mistakes of the speaker in the text, so that they can be corrected.",
    ),
    "openai": SpeechService(
        label="OpenAI-compatible",
        base_url="https://api.openai.com/v1/",
        model="gpt-transcribe",
        key_page=PROVIDERS["openai"].key_page,
        note="The model may correct mistakes of the speaker silently. The correction then does not show them.",
    ),
}


def default_choice(provider: ProviderId) -> SpeechChoice:
    """The service that fits a provider of the language model."""
    if provider in ("gemini", "openai"):
        return provider
    return "off"
