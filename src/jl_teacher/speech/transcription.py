"""Speech to text behind a small protocol, with one class per service (fake in tests/fakes.py)."""

import base64
import logging
import re
from typing import Literal, Protocol, assert_never

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.audio import Recording
from jl_teacher.catalogue import Text
from jl_teacher.config import Settings
from jl_teacher.kana import contains_japanese
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.providers import PROVIDERS, provider_label, provider_of
from jl_teacher.llm.transport import ApiTransport, Endpoint
from jl_teacher.urls import TRANSCRIPTIONS_PATH

logger = logging.getLogger(__name__)

INTERACTIONS_PATH = "interactions"
NOT_RECOGNIZED = Text("recording.not_recognized")
# The services recognize the format by the name of the file
EXTENSIONS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3", "audio/wav": "wav"}
_JAPANESE = r"[\u3001-\u30ff\u3400-\u9fff\uff01-\uff5e]"  # punctuation, Kana, Kanji, full-width forms
_SPACES = re.compile(rf"(?<={_JAPANESE})\s+|\s+(?={_JAPANESE})")
_FULL_WIDTH = str.maketrans("?!", "？！")


class Transcriber(Protocol):
    """What the app needs from a speech to text service."""

    def transcribe(self, recording: Recording) -> str:
        """Recognize speech.

        Args:
            recording: The validated recording.

        Returns:
            The text in the spoken language, empty if nothing was said.
        """


class _Content(BaseModel):
    text: str = ""


class _Step(BaseModel):
    content: list[_Content] = []


class _Interaction(BaseModel):
    status: Literal["completed"]
    steps: list[_Step] = []  # missing if nothing was said


def normalize(text: str) -> str:
    """Write Japanese text the usual way: the model puts spaces around digits and uses half-width ? and !.

    Args:
        text: The transcript of the model.

    Returns:
        The text. Without Japanese characters only the spaces around it are removed.
    """
    if not contains_japanese(text):
        return text.strip()
    return _SPACES.sub("", text).translate(_FULL_WIDTH).strip()


class GeminiTranscriber:
    """Interactions API of Gemini. `verbatim` keeps mistakes of the speaker as far as the model hears them."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        self._model = settings.model_transcription
        key = settings.speech_api_key
        headers = {"x-goog-api-key": key} if key else None
        endpoint = Endpoint(provider_label(settings.speech_base_url), settings.speech_base_url, headers)
        self._transport = ApiTransport(endpoint, transport)

    def transcribe(self, recording: Recording) -> str:
        """Recognize speech.

        Args:
            recording: The validated recording.

        Returns:
            The normalized text, empty if nothing was said.

        Raises:
            LLMError: If the request fails or the answer is not usable.
        """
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
            raise LLMError(NOT_RECOGNIZED) from exc
        return normalize("".join(content.text for step in interaction.steps for content in step.content))


class _Transcription(BaseModel):
    text: str


class OpenAITranscriber:
    """Transcriptions API of OpenAI, which other services also offer."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        self._model = settings.model_transcription
        base_url = settings.speech_base_url
        headers = PROVIDERS[provider_of(base_url)].headers(settings.speech_api_key)
        self._label = provider_label(base_url)
        self._transport = ApiTransport(Endpoint(self._label, base_url, headers), transport)

    def transcribe(self, recording: Recording) -> str:
        """Recognize speech.

        Args:
            recording: The validated recording.

        Returns:
            The normalized text, empty if nothing was said.

        Raises:
            LLMError: If the request fails or the answer is not usable.
        """
        name = f"recording.{EXTENSIONS[recording.mime]}"
        files = {"file": (name, recording.data, recording.mime)}
        response = self._transport.request("POST", TRANSCRIPTIONS_PATH, {"model": self._model}, files=files)
        try:
            return normalize(_Transcription.model_validate_json(response.content).text)
        except ValidationError as exc:
            logger.error("%s returned no usable transcript (model %s): %s", self._label, self._model, exc)
            raise LLMError(NOT_RECOGNIZED) from exc


def create_transcriber(settings: Settings) -> Transcriber | None:
    """The client for speech to text.

    Args:
        settings: The settings of the app.

    Returns:
        The client for the service in the settings, None if speech to text is switched off.
    """
    match settings.speech_service:
        case "gemini":
            return GeminiTranscriber(settings)
        case "openai":
            return OpenAITranscriber(settings)
        case "off":
            return None
        case _:
            assert_never(settings.speech_service)
