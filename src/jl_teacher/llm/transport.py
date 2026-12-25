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

# 429 and 5xx are retried with exponential back-off; Gemini reports overload as 503
MAX_RETRIES = 5
RETRY_STATUS = (408, 409, 429)
FIRST_RETRY_SECONDS = 0.5
MAX_RETRY_SECONDS = 8.0
MAX_RETRY_AFTER_SECONDS = 120.0
TIMEOUT_SECONDS = 90
LOGGED_BODY_CHARS = 500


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


class GeminiTransport:
    """POST requests to one of the Gemini endpoints."""

    def __init__(self, base_url: str, headers: dict[str, str], transport: httpx2.BaseTransport | None = None):
        self._client = httpx2.Client(base_url=base_url, headers=headers, timeout=TIMEOUT_SECONDS, transport=transport)

    def post(self, path: str, payload: dict[str, Any], stream: bool = False) -> httpx2.Response:
        """POST with retries. Returns a successful response (body unread if `stream`) or raises LLMError.

        Args:
            path: Path below the base URL.
            payload: JSON body with the key `model`.
            stream: Leave the body unread. The caller closes the response.
        """
        for attempt in range(MAX_RETRIES + 1):
            response: httpx2.Response | None = None
            body = ""
            try:
                request = self._client.build_request("POST", path, json=payload)
                response = self._client.send(request, stream=stream)
                if response.is_success:
                    return response
                response.read()
                body = response.text
                failure = f"HTTP {response.status_code}: {body[:LOGGED_BODY_CHARS]}"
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
        raise LLMError(status_message(status, payload["model"], body))
