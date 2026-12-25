"""LLM access behind a small protocol: Gemini via its OpenAI-compatible endpoint (fake in tests/fakes.py).

Plain HTTP instead of the OpenAI SDK, because the SDK needs a compiled package (jiter) without Android wheels.
"""

import logging
import random
import time
from collections.abc import Iterator
from typing import Any, Protocol, TypeVar

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.config import Settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# 429 and 5xx are retried with exponential back-off; Gemini reports overload as 503
MAX_RETRIES = 5
RETRY_STATUS = (408, 409, 429)
FIRST_RETRY_SECONDS = 0.5
MAX_RETRY_SECONDS = 8.0
MAX_RETRY_AFTER_SECONDS = 120.0
TIMEOUT_SECONDS = 90
COMPLETIONS_PATH = "chat/completions"
STREAM_END = "[DONE]"
LOGGED_BODY_CHARS = 500


class LLMError(RuntimeError):
    """The model returned no usable answer or the API failed. The message is safe to show to users."""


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


def _status_message(status: int | None) -> str:
    if status == 429:
        return "The Gemini API quota is exhausted. Please try again later."
    if status is not None and status >= 500:
        return "The Gemini API is currently unavailable. Please try again later."
    return "The request to the Gemini API failed."


def _retry_delay(attempt: int, response: httpx2.Response | None) -> float:
    """Seconds before the next attempt: the server's `Retry-After` if usable, otherwise exponential with jitter."""
    try:
        requested = float(response.headers.get("retry-after", "")) if response is not None else 0.0
    except ValueError:  # missing or an HTTP date
        requested = 0.0
    if 0 < requested <= MAX_RETRY_AFTER_SECONDS:
        return requested
    # random jitter spreads the retries, it is not security relevant
    delay = min(FIRST_RETRY_SECONDS * 2**attempt, MAX_RETRY_SECONDS)
    return delay * random.uniform(0.75, 1.0)  # noqa: S311  # nosec B311


def _payload(model: str, messages: list[dict[str, Any]], effort: str | None, **extra: Any) -> dict[str, Any]:
    """Request body; `reasoning_effort` is left out when not configured."""
    payload = {"model": model, "messages": messages, **extra}
    return {**payload, "reasoning_effort": effort} if effort else payload


class GeminiClient:
    """Gemini through the OpenAI-compatible endpoint (the API does not support `seed`)."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        self._client = httpx2.Client(
            base_url=settings.gemini_base_url,
            headers={"Authorization": f"Bearer {settings.gemini_api_key}"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    def parse(
        self, model: str, messages: list[dict[str, Any]], schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Structured answer. Raises LLMError on API failures or an unusable answer."""
        json_schema = {"name": schema.__name__, "strict": True, "schema": schema.model_json_schema()}
        response_format = {"type": "json_schema", "json_schema": json_schema}
        response = self._send(
            _payload(model, messages, effort, temperature=temperature, response_format=response_format)
        )
        try:
            content = _Completion.model_validate_json(response.content).first.message.content
            return schema.model_validate_json(content or "")
        except ValidationError as exc:
            logger.error("Gemini returned no usable structured answer (model %s): %s", model, exc)
            raise LLMError("The model returned no usable answer.") from exc

    def stream(self, model: str, messages: list[dict[str, Any]], effort: str | None) -> Iterator[str]:
        """Streamed answer text. Raises LLMError on API failures (also mid-stream)."""
        response = self._send(_payload(model, messages, effort, stream=True), stream=True)
        try:
            for event in httpx2.EventSource(response):
                if event.data == STREAM_END:
                    return
                chunk = _Completion.model_validate_json(event.data)
                if chunk.error:
                    logger.error("Gemini failed during the stream (model %s): %s", model, chunk.error)
                    raise LLMError(_status_message(None))
                if chunk.first.delta.content:
                    yield chunk.first.delta.content
        except (httpx2.HTTPError, ValidationError) as exc:
            logger.error("Gemini stream broke off (model %s): %s", model, exc)
            raise LLMError(_status_message(None)) from exc
        finally:
            response.close()

    def _send(self, payload: dict[str, Any], stream: bool = False) -> httpx2.Response:
        """POST with retries. Returns a successful response (body unread if `stream`) or raises LLMError."""
        for attempt in range(MAX_RETRIES + 1):
            response: httpx2.Response | None = None
            try:
                request = self._client.build_request("POST", COMPLETIONS_PATH, json=payload)
                response = self._client.send(request, stream=stream)
                if response.is_success:
                    return response
                response.read()
                failure = f"HTTP {response.status_code}: {response.text[:LOGGED_BODY_CHARS]}"
            except httpx2.HTTPError as exc:
                failure = f"{type(exc).__name__}: {exc}"
            finally:
                if response is not None and not response.is_success:
                    response.close()
            status = response.status_code if response is not None else None
            retryable = status is None or status in RETRY_STATUS or status >= 500
            if not retryable or attempt == MAX_RETRIES:
                break
            delay = _retry_delay(attempt, response)
            logger.warning("Gemini request failed (%s), retrying in %.1f s", failure, delay)
            time.sleep(delay)
        logger.error("Gemini request failed (model %s): %s", payload["model"], failure)
        raise LLMError(_status_message(status))
