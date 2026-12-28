"""Cancelling running requests. The browser gives each request to the model an id in the header REQUEST_ID_HEADER."""

import threading
from collections.abc import Iterator
from typing import TypeVar, cast

from flask import Blueprint, Response, current_app, jsonify, request
from pydantic import BaseModel

from jl_teacher.audio import Recording
from jl_teacher.catalogue import Text
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.messages import Messages
from jl_teacher.speech.transcription import Transcriber

T = TypeVar("T", bound=BaseModel)

REQUEST_ID_HEADER = "X-Request-Id"
CANCELLED = Text("error.cancelled")
EXTENSION_KEY = "jl_cancellations"
MAX_DECISIONS = 1000  # the oldest ones are forgotten

bp = Blueprint("cancellation", __name__, url_prefix="/api/requests/<string(maxlength=64):request_id>")


class Cancellations:
    """Decides for each request whether it is cancelled or its result is stored. The first decision counts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._decisions: dict[str, bool] = {}  # request id -> cancelled, oldest first

    def _decide(self, request_id: str, cancelled: bool) -> bool:
        with self._lock:
            decision = self._decisions.setdefault(request_id, cancelled)
            if len(self._decisions) > MAX_DECISIONS:
                del self._decisions[next(iter(self._decisions))]
            return decision

    def cancel(self, request_id: str) -> bool:
        """Cancel a request, even if it has not arrived yet.

        Args:
            request_id: The id of the request.

        Returns:
            False if its result is already stored.
        """
        return self._decide(request_id, True)

    def keep(self, request_id: str) -> bool:
        """Announce that the result is stored now.

        Args:
            request_id: The id of the request.

        Returns:
            False if the request was cancelled before.
        """
        return not self._decide(request_id, False)

    def is_cancelled(self, request_id: str) -> bool:
        """Whether a request was cancelled.

        Args:
            request_id: The id of the request.

        Returns:
            True if `cancel` came before `keep`.
        """
        with self._lock:
            return self._decisions.get(request_id, False)


def _cancellations() -> Cancellations:
    return cast(Cancellations, current_app.extensions[EXTENSION_KEY])


def keep_result() -> bool:
    """Announce that the result of the current request is stored next.

    Returns:
        False if the request was cancelled. Then nothing may be stored.
    """
    request_id = request.headers.get(REQUEST_ID_HEADER)
    return request_id is None or _cancellations().keep(request_id)


def _check() -> None:
    request_id = request.headers.get(REQUEST_ID_HEADER)
    if request_id is not None and _cancellations().is_cancelled(request_id):
        raise LLMError(CANCELLED)


class CancellableLLM:
    """LLM client that sends nothing more for the current request and stops its stream once it was cancelled."""

    def __init__(self, client: LLMClient):
        self._client = client

    def parse(
        self, model: str, messages: Messages, schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Request a structured answer, see `LLMClient.parse`.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            schema: The structure of the answer.
            effort: The reasoning effort, None to leave it out.
            temperature: 0 for the most probable answer.

        Returns:
            The validated answer.

        Raises:
            LLMError: If the request fails or was cancelled.
        """
        _check()
        return self._client.parse(model, messages, schema, effort, temperature=temperature)

    def stream(self, model: str, messages: Messages, effort: str | None) -> Iterator[str]:
        """Request a text, see `LLMClient.stream`.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            effort: The reasoning effort, None to leave it out.

        Yields:
            The answer in pieces.

        Raises:
            LLMError: If the request fails or was cancelled.
        """
        _check()
        for piece in self._client.stream(model, messages, effort):
            _check()
            yield piece


class CancellableTranscriber:
    """Transcriber that sends nothing for the current request once it was cancelled."""

    def __init__(self, transcriber: Transcriber):
        self._transcriber = transcriber

    def transcribe(self, recording: Recording) -> str:
        """Recognize speech, see `Transcriber.transcribe`.

        Args:
            recording: The validated recording.

        Returns:
            The text, empty if nothing was said.

        Raises:
            LLMError: If the request fails or was cancelled.
        """
        _check()
        return self._transcriber.transcribe(recording)


@bp.post("/cancel")
def cancel(request_id: str) -> Response:
    """Cancel a request.

    Args:
        request_id: The id from the header REQUEST_ID_HEADER.

    Returns:
        `{"cancelled": bool}`, false if the result is already stored.
    """
    return jsonify({"cancelled": _cancellations().cancel(request_id)})
