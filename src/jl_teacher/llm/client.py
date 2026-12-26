"""LLM access behind a small protocol, implemented for OpenAI-compatible endpoints (fake in tests/fakes.py)."""

import logging
from collections.abc import Iterator
from typing import Any, Protocol, TypeVar

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.config import Settings
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.llm.transport import ApiTransport, Endpoint, blocked, connection_error, status_error
from jl_teacher.urls import COMPLETIONS_PATH, host

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

STREAM_END = "[DONE]"
REFUSED = "The model refused to answer. Please change the input."
CUT_OFF = "The answer is too long for the model and was cut off. Please try again or shorten the input."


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
    refusal: str | None = None


class _Choice(BaseModel):
    message: _Content = _Content()  # complete answer
    delta: _Content = _Content()  # piece of a streamed answer
    finish_reason: str | None = None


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


def llm_endpoint(settings: Settings) -> Endpoint:
    """The endpoint for the language model."""
    provider = PROVIDERS[settings.llm_provider]
    label = host(settings.llm_base_url) if settings.llm_provider == "other" else provider.label
    return Endpoint(label, settings.llm_base_url, provider.headers(settings.llm_api_key), provider.time_limit)


class OpenAICompatibleClient:
    """Chat Completions API of a provider. `seed` is not used, because not every provider supports it."""

    def __init__(self, endpoint: Endpoint, transport: httpx2.BaseTransport | None = None):
        self._transport = ApiTransport(endpoint, transport)
        self._label = endpoint.label

    def _check(self, choice: _Choice, model: str) -> None:
        """Raise LLMError if the model did not finish its answer."""
        if choice.finish_reason == "content_filter":
            message = blocked(self._label)
        elif choice.message.refusal or choice.delta.refusal:
            message = REFUSED
        elif choice.finish_reason == "length":
            message = CUT_OFF
        else:
            return
        logger.error("%s did not finish the answer (model %s, reason %s)", self._label, model, choice.finish_reason)
        raise LLMError(message)

    def parse(
        self, model: str, messages: list[dict[str, Any]], schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Structured answer. Raises LLMError on API failures or an unusable answer."""
        json_schema = {"name": schema.__name__, "strict": True, "schema": schema.model_json_schema()}
        response_format = {"type": "json_schema", "json_schema": json_schema}
        payload = _payload(model, messages, effort, temperature=temperature, response_format=response_format)
        response = self._transport.request("POST", COMPLETIONS_PATH, payload)
        try:
            choice = _Completion.model_validate_json(response.content).first
            self._check(choice, model)
            return schema.model_validate_json(choice.message.content or "")
        except ValidationError as exc:
            logger.error("%s returned no usable structured answer (model %s): %s", self._label, model, exc)
            raise LLMError("The model returned no usable answer.") from exc

    def stream(self, model: str, messages: list[dict[str, Any]], effort: str | None) -> Iterator[str]:
        """Streamed answer text. Raises LLMError on API failures (also mid-stream)."""
        response = self._transport.request(
            "POST", COMPLETIONS_PATH, _payload(model, messages, effort, stream=True), stream=True
        )
        try:
            for event in httpx2.EventSource(response):
                if event.data == STREAM_END:
                    return
                chunk = _Completion.model_validate_json(event.data)
                if chunk.error:
                    logger.error("%s failed during the stream (model %s): %s", self._label, model, chunk.error)
                    raise status_error(self._label, None)
                if chunk.first.delta.content:
                    yield chunk.first.delta.content
                self._check(chunk.first, model)
        except (httpx2.HTTPError, ValidationError) as exc:
            logger.error("%s stream broke off (model %s): %s", self._label, model, exc)
            raise connection_error(self._label, exc) from exc
        finally:
            response.close()
