"""Speech to text behind a small protocol: Gemini Transcribe through the Interactions API (fake in tests/fakes.py)."""

import base64
import logging
import re
from typing import Literal, Protocol

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.audio import Recording
from jl_teacher.config import Settings
from jl_teacher.kana import contains_japanese
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.transport import ApiTransport, Endpoint

logger = logging.getLogger(__name__)

INTERACTIONS_PATH = "interactions"
_JAPANESE = r"[\u3001-\u30ff\u3400-\u9fff\uff01-\uff5e]"  # punctuation, Kana, Kanji, full-width forms
_SPACES = re.compile(rf"(?<={_JAPANESE})\s+|\s+(?={_JAPANESE})")
_FULL_WIDTH = str.maketrans("?!", "？！")


class Transcriber(Protocol):
    """What the app needs from a speech to text service."""

    def transcribe(self, recording: Recording) -> str:
        """Return the spoken text in the spoken language, empty if nothing was said."""


class _Content(BaseModel):
    text: str = ""


class _Step(BaseModel):
    content: list[_Content] = []


class _Interaction(BaseModel):
    status: Literal["completed"]
    steps: list[_Step] = []  # missing if nothing was said


def normalize(text: str) -> str:
    """Write Japanese text the usual way: the model puts spaces around digits and uses half-width ? and !."""
    if not contains_japanese(text):
        return text.strip()
    return _SPACES.sub("", text).translate(_FULL_WIDTH).strip()


class GeminiTranscriber:
    """Gemini Transcribe. `verbatim` keeps mistakes of the speaker as far as the model hears them."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        self._model = settings.model_transcription
        key = settings.speech_api_key
        headers = {"x-goog-api-key": key} if key else None
        self._transport = ApiTransport(Endpoint("Gemini", settings.gemini_native_base_url, headers), transport)

    def transcribe(self, recording: Recording) -> str:
        """Spoken text, normalized. Raises LLMError on API failures."""
        audio = {"type": "audio", "data": base64.b64encode(recording.data).decode("ascii"), "mime_type": recording.mime}
        payload = {
            "model": self._model,
            "store": False,
            "input": [audio],
            "generation_config": {"transcription_config": {"mode": {"type": "verbatim"}}},
        }
        response = self._transport.request("POST", INTERACTIONS_PATH, payload)
        try:
            interaction = _Interaction.model_validate_json(response.content)
        except ValidationError as exc:
            logger.error("Gemini returned no usable transcript (model %s): %s", self._model, exc)
            raise LLMError("The speech could not be recognized. Please try again.") from exc
        return normalize("".join(content.text for step in interaction.steps for content in step.content))
