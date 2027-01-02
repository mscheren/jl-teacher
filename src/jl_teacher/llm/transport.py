"""HTTP access to the API of a provider with retries, shared by everything that uses a model.

Plain HTTP instead of the OpenAI SDK, because the SDK needs a compiled package (jiter) without Android wheels.
"""

import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx2

from jl_teacher.catalogue import Text
from jl_teacher.llm.capabilities import Capabilities
from jl_teacher.llm.errors import InvalidKeyError, InvalidRequestError, LLMError, QuotaError

logger = logging.getLogger(__name__)

CONNECT_SECONDS = 10.0
STREAM_PAUSE_SECONDS = 30.0  # a streamed answer may always pause this long, even close to the time limit
# 429 and 5xx are retried with exponential back-off, for example Gemini reports overload as 503
MAX_RETRIES = 5
NO_CONNECTION = (httpx2.ConnectError, httpx2.ConnectTimeout)
CONNECT_RETRIES = 1  # without a network connection waiting rarely helps
RETRY_STATUS = (408, 409, 429)
INVALID_REQUEST = (400, 422)
FIRST_RETRY_SECONDS = 0.5
MAX_RETRY_SECONDS = 8.0
LOGGED_BODY_CHARS = 500
INVALID_KEY = re.compile(r"(?:api|auth) key", re.IGNORECASE)  # in the body of 400, as Gemini answers
NO_API_KEY = Text("model.no_key")
NO_CREDIT = "insufficient_quota"  # error code of 429 if waiting does not help
CONTENT_FILTER = ("content_filter", "content_policy_violation")  # error codes of 400


@dataclass(frozen=True)
class Endpoint:
    """Where the requests go. `headers` contain the API key, None if no key is set: every request then fails."""

    label: str  # name of the provider in messages
    base_url: str
    headers: dict[str, str] | None = field(repr=False)
    time_limit: float = 60.0  # seconds for a request with its retries, without the upload of the body
    capabilities: Capabilities = Capabilities()  # start values for all models


def no_answer(label: str) -> Text:
    """The text about an exceeded time limit.

    Args:
        label: Name of the provider.

    Returns:
        The text for the user.
    """
    return Text("model.no_answer", provider=label)


def blocked(label: str) -> Text:
    """The text about a request or an answer that a content filter stopped.

    Args:
        label: Name of the provider.

    Returns:
        The text for the user.
    """
    return Text("model.blocked", provider=label)


def status_error(label: str, status: int | None, model: str = "", body: str = "") -> LLMError:
    """The error for a failed request.

    Args:
        label: Name of the provider.
        status: HTTP status, None if there was no HTTP error status.
        model: The requested model, empty if the request is not for a model.
        body: The response. It is only evaluated, never part of the text.

    Returns:
        The error with a text for the user, `QuotaError` for an exhausted quota, `InvalidKeyError` for an unknown key,
        `InvalidRequestError` for a rejected content.
    """
    if status == 429:
        if NO_CREDIT in body:
            return QuotaError(Text("model.no_credit", provider=label))
        return QuotaError(Text("model.no_quota", provider=label))
    if status == 401 or (status == 400 and INVALID_KEY.search(body)):
        return InvalidKeyError(Text("model.invalid_key", provider=label))
    if status == 400 and any(code in body for code in CONTENT_FILTER):
        text = blocked(label)
    elif status == 403:
        text = Text("model.no_access", provider=label)
    elif status == 404 and not model:
        text = Text("model.no_function", provider=label)
    elif status == 404:
        text = Text("model.unknown", provider=label, model=model)
    elif status is not None and status >= 500:
        text = Text("model.unavailable", provider=label)
    else:
        text = Text("model.failed", provider=label)
        if status in INVALID_REQUEST:
            return InvalidRequestError(text, body)
    return LLMError(text)


def connection_error(label: str, exc: Exception) -> LLMError:
    """The error for a request that failed without an HTTP status.

    Args:
        label: Name of the provider.
        exc: The error of the HTTP client, or of the check of a streamed answer.

    Returns:
        The error with a text for the user.
    """
    if isinstance(exc, NO_CONNECTION):
        return LLMError(Text("model.not_reachable", provider=label))
    if isinstance(exc, httpx2.TimeoutException):
        return LLMError(no_answer(label))
    return status_error(label, None)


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


def _timeout(deadline: float) -> httpx2.Timeout:
    remaining = max(deadline - time.monotonic(), 1.0)
    return httpx2.Timeout(remaining, connect=min(CONNECT_SECONDS, remaining))


def _is_retryable(response: httpx2.Response | None) -> bool:
    if response is None:
        return True
    if response.status_code == 429 and NO_CREDIT in response.text:
        return False
    return response.status_code in RETRY_STATUS or response.status_code >= 500


class _Retries:
    """Decides after every failed attempt of a request about the next one."""

    def __init__(self, deadline: float):
        self._deadline = deadline
        self._failed = 0
        self._refused = 0  # attempts without a connection

    def delay(self, failure: httpx2.Response | httpx2.HTTPError) -> float | None:
        """Count a failed attempt.

        Args:
            failure: The error response or the error of the connection.

        Returns:
            Seconds before the next attempt, None if there is none.
        """
        response = failure if isinstance(failure, httpx2.Response) else None
        delay = _retry_delay(self._failed, response)
        self._failed += 1
        self._refused += isinstance(failure, NO_CONNECTION)
        if not _is_retryable(response) or self._failed > MAX_RETRIES or self._refused > CONNECT_RETRIES:
            return None
        return delay if time.monotonic() + delay < self._deadline else None


class ApiTransport:
    """Requests to an endpoint."""

    def __init__(self, endpoint: Endpoint, transport: httpx2.BaseTransport | None = None):
        self._endpoint = endpoint
        self._client = httpx2.Client(base_url=endpoint.base_url, headers=endpoint.headers, transport=transport)

    @property
    def label(self) -> str:
        """Name of the provider."""
        return self._endpoint.label

    def _send(self, request: httpx2.Request, stream: bool, deadline: float) -> httpx2.Response:
        """One attempt until the deadline. The body of an error response is read."""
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

    def deadline(self) -> float:
        """The end of the time limit for a request that starts now.

        Returns:
            The time for `request`, as in `time.monotonic()`.
        """
        return time.monotonic() + self._endpoint.time_limit

    def request(  # pylint: disable=too-many-arguments
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        stream: bool = False,
        deadline: float | None = None,
    ) -> httpx2.Response:
        """Send a request with retries within the time limit. Fails at once if the server asks for a wait beyond it.

        Args:
            method: HTTP method.
            path: Path below the base URL.
            payload: JSON body with the key `model`.
            files: Uploads as (file name, content, MIME type) by field. The payload is then sent as form fields.
            stream: Leave the body unread. The caller closes the response.
            deadline: Shared by several requests, see `deadline()`. By default the request has its own time limit.

        Returns:
            The successful response, its body unread if `stream`.

        Raises:
            LLMError: If the request fails, see `status_error` for the types.
        """
        if self._endpoint.headers is None:
            raise LLMError(NO_API_KEY)
        model = payload["model"] if payload else ""
        deadline = deadline or self.deadline()
        retries = _Retries(deadline)
        while True:
            try:
                request = self._client.build_request(
                    method,
                    path,
                    timeout=_timeout(deadline),
                    files=files,
                    data=payload if files else None,
                    json=None if files else payload,
                )
                response = self._send(request, stream, deadline)
                if response.is_success:
                    return response
                delay = retries.delay(response)
                failure = f"HTTP {response.status_code}: {response.text[:LOGGED_BODY_CHARS]}"
                error = status_error(self.label, response.status_code, model, response.text)
            except httpx2.HTTPError as exc:
                delay = retries.delay(exc)
                failure = f"{type(exc).__name__}: {exc}"
                error = connection_error(self.label, exc)
            if delay is None:
                logger.error("%s request failed (model %s): %s", self.label, model or "-", failure)
                raise error
            logger.warning("%s request failed (%s), retrying in %.1f s", self.label, failure, delay)
            time.sleep(delay)
