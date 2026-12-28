"""Presets of the services for speech to text."""

from dataclasses import dataclass
from typing import Literal

from jl_teacher.catalogue import Text
from jl_teacher.llm.providers import PROVIDERS, ProviderId
from jl_teacher.urls import GEMINI_HOST

SpeechServiceId = Literal["gemini", "openai"]
SpeechChoice = Literal["gemini", "openai", "off"]


@dataclass(frozen=True)
class SpeechService:
    """A preset. The address and the model can be changed."""

    label: str | Text
    base_url: str
    model: str
    key_page: str
    note: Text


SPEECH_SERVICES: dict[SpeechServiceId, SpeechService] = {
    "gemini": SpeechService(
        label="Gemini Transcribe",
        base_url=f"https://{GEMINI_HOST}/v1beta/",
        model="gemini-transcribe-1",
        key_page=PROVIDERS["gemini"].key_page,
        note=Text("recording.gemini_note"),
    ),
    "openai": SpeechService(
        label=Text("recording.openai_compatible"),
        base_url="https://api.openai.com/v1/",
        model="gpt-transcribe",
        key_page=PROVIDERS["openai"].key_page,
        note=Text("recording.openai_note"),
    ),
}


def default_choice(provider: ProviderId) -> SpeechChoice:
    """The service that fits a provider of the language model.

    Args:
        provider: The provider of the language model.

    Returns:
        The service, `off` if the provider has none.
    """
    if provider in ("gemini", "openai"):
        return provider
    return "off"
