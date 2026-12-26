"""HTTP access to the Gemini API with retries, shared by the chat models and the transcription.

Plain HTTP instead of the OpenAI SDK, because the SDK needs a compiled package (jiter) without Android wheels.
"""

import logging
import random
import time
from typing import Any

import httpx2

from jl_teacher.llm.errors import LLMError

logger = logging.getLogger(__name__)

TIME_LIMIT_SECONDS = 60.0  # for a request with its retries. The time to upload the body is not limited.
CONNECT_SECONDS = 10.0
STREAM_PAUSE_SECONDS = 30.0  # a streamed answer may always pause this long, even close to the time limit
# 429 and 5xx are retried with exponential back-off; Gemini reports overload as 503
MAX_RETRIES = 5
RETRY_STATUS = (408, 409, 429)
FIRST_RETRY_SECONDS = 0.5
MAX_RETRY_SECONDS = 8.0
LOGGED_BODY_CHARS = 500
NO_API_KEY = "No API key is set. Please open the settings."
NO_ANSWER = "Gemini did not answer in time. Please try again later."


def status_message(status: int | None, model: str = "", body: str = "") -> str:
    """Message for users about a failed request.

    Args:
        status: HTTP status, None if there was no HTTP error status.
        model: The requested model.
        body: The response. It is only evaluated, never part of the message.
    """
    if status == 401 or (status == 400 and "api key" in body.lower()):  # Gemini answers an invalid key with 400
        return "The Gemini API key is not valid. Please check it in the settings."
    if status == 403:
        return "The Gemini API key has no access. Please check the key and its Google project."
    if status == 404:
        return f'The Gemini model "{model}" is not available. Please check the model in the settings.'
    if status == 429:
        return "The Gemini API quota is exhausted. Please try again later."
    if status is not None and status >= 500:
        return "The Gemini API is currently unavailable. Please try again later."
    return "The request to the Gemini API failed."


def error_message(exc: Exception) -> str:
    """Message for users about a request that failed without an HTTP status."""
    return NO_ANSWER if isinstance(exc, httpx2.TimeoutException) else status_message(None)


def _retry_delay(attempt: int, response: httpx2.Response | None) -> float:
    """Seconds before the next attempt: the server's `Retry-After` if present, otherwise exponential with jitter."""
    try:
        requested = float(response.headers.get("retry-after", "")) if response is not None else 0.0
    except ValueError:  # missing or an HTTP date
        requested = 0.0
    if requested > 0:
        return requested
    # random jitter spreads the retries, it is not security relevant
    delay = min(FIRST_RETRY_SECONDS * 2**attempt, MAX_RETRY_SECONDS)
    return delay * random.uniform(0.75, 1.0)  # noqa: S311  # nosec B311


class GeminiTransport:
    """POST requests to one of the Gemini endpoints."""

    def __init__(self, base_url: str, headers: dict[str, str] | None, transport: httpx2.BaseTransport | None = None):
        """`headers` contain the API key. None if no key is set, every request then fails with NO_API_KEY."""
        self._has_key = headers is not None
        self._client = httpx2.Client(base_url=base_url, headers=headers, transport=transport)

    def _send(self, path: str, payload: dict[str, Any], stream: bool, deadline: float) -> httpx2.Response:
        """One attempt until the deadline. The body of an error response is read."""
        remaining = max(deadline - time.monotonic(), 1.0)
        timeout = httpx2.Timeout(remaining, connect=min(CONNECT_SECONDS, remaining))
        request = self._client.build_request("POST", path, json=payload, timeout=timeout)
        response = self._client.send(request, stream=stream)
        if response.is_success:
            # the client reads this value when it starts to read the body
            request.extensions["timeout"]["read"] = max(deadline - time.monotonic(), STREAM_PAUSE_SECONDS)
            return response
        try:
            response.read()
        finally:
            response.close()
        return response

    def post(self, path: str, payload: dict[str, Any], stream: bool = False) -> httpx2.Response:
        """POST with retries within the time limit. Fails at once if the server asks for a wait beyond it.

        Returns a successful response (body unread if `stream`) or raises LLMError.

        Args:
            path: Path below the base URL.
            payload: JSON body with the key `model`.
            stream: Leave the body unread. The caller closes the response.
        """
        if not self._has_key:
            raise LLMError(NO_API_KEY)
        deadline = time.monotonic() + TIME_LIMIT_SECONDS
        for attempt in range(MAX_RETRIES + 1):
            response: httpx2.Response | None = None
            try:
                response = self._send(path, payload, stream, deadline)
                if response.is_success:
                    return response
                failure = f"HTTP {response.status_code}: {response.text[:LOGGED_BODY_CHARS]}"
                message = status_message(response.status_code, payload["model"], response.text)
            except httpx2.HTTPError as exc:
                failure = f"{type(exc).__name__}: {exc}"
                message = error_message(exc)
            retryable = response is None or response.status_code in RETRY_STATUS or response.status_code >= 500
            delay = _retry_delay(attempt, response)
            if not retryable or attempt == MAX_RETRIES or time.monotonic() + delay >= deadline:
                break
            logger.warning("Gemini request failed (%s), retrying in %.1f s", failure, delay)
            time.sleep(delay)
        logger.error("Gemini request failed (model %s): %s", payload["model"], failure)
        raise LLMError(message)
