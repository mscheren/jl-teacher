"""LLM access behind a small protocol: Gemini via its OpenAI-compatible endpoint (fake in tests/fakes.py)."""

import logging
from collections.abc import Iterator
from typing import Any, Protocol, TypeVar

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.config import Settings
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.transport import GeminiTransport, error_message, status_message

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

COMPLETIONS_PATH = "chat/completions"
STREAM_END = "[DONE]"


class LLMClient(Protocol):
    """What the services need from a language model."""

    def parse(
        self, model: str, messages: list[dict[str, Any]], schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Return a structured answer validated against `schema`."""

    def stream(self, model: str, messages: list[dict[str, Any]], effort: str | None) -> Iterator[str]:
        """Yield the answer text in pieces."""


class _Content(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _Content = _Content()  # complete answer
    delta: _Content = _Content()  # piece of a streamed answer


class _Completion(BaseModel):
    choices: list[_Choice] = []
    error: Any = None  # set when the API fails in the middle of a stream

    @property
    def first(self) -> _Choice:
        """The first choice; an empty one if the API sent none (e.g. usage chunks)."""
        return self.choices[0] if self.choices else _Choice()


def _payload(model: str, messages: list[dict[str, Any]], effort: str | None, **extra: Any) -> dict[str, Any]:
    """Request body; `reasoning_effort` is left out when not configured."""
    payload = {"model": model, "messages": messages, **extra}
    return {**payload, "reasoning_effort": effort} if effort else payload


class GeminiClient:
    """Gemini through the OpenAI-compatible endpoint (the API does not support `seed`)."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        key = settings.gemini_api_key
        headers = {"Authorization": f"Bearer {key}"} if key else None
        self._transport = GeminiTransport(settings.gemini_base_url, headers, transport)

    def parse(
        self, model: str, messages: list[dict[str, Any]], schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Structured answer. Raises LLMError on API failures or an unusable answer."""
        json_schema = {"name": schema.__name__, "strict": True, "schema": schema.model_json_schema()}
        response_format = {"type": "json_schema", "json_schema": json_schema}
        payload = _payload(model, messages, effort, temperature=temperature, response_format=response_format)
        response = self._transport.post(COMPLETIONS_PATH, payload)
        try:
            content = _Completion.model_validate_json(response.content).first.message.content
            return schema.model_validate_json(content or "")
        except ValidationError as exc:
            logger.error("Gemini returned no usable structured answer (model %s): %s", model, exc)
            raise LLMError("The model returned no usable answer.") from exc

    def stream(self, model: str, messages: list[dict[str, Any]], effort: str | None) -> Iterator[str]:
        """Streamed answer text. Raises LLMError on API failures (also mid-stream)."""
        response = self._transport.post(COMPLETIONS_PATH, _payload(model, messages, effort, stream=True), stream=True)
        try:
            for event in httpx2.EventSource(response):
                if event.data == STREAM_END:
                    return
                chunk = _Completion.model_validate_json(event.data)
                if chunk.error:
                    logger.error("Gemini failed during the stream (model %s): %s", model, chunk.error)
                    raise LLMError(status_message(None))
                if chunk.first.delta.content:
                    yield chunk.first.delta.content
        except (httpx2.HTTPError, ValidationError) as exc:
            logger.error("Gemini stream broke off (model %s): %s", model, exc)
            raise LLMError(error_message(exc)) from exc
        finally:
            response.close()
