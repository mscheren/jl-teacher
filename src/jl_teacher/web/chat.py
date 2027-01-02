"""Chat API for the sessions that take questions: store the user's message and stream the assistant's answer as NDJSON.

Each line of the stream is a ChatEvent: `user`, `delta` for each piece of the answer, then `done` or `error`.
"""

import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from typing import cast

from flask import Blueprint, Response, current_app, request, stream_with_context

from jl_teacher.catalogue import Text
from jl_teacher.images import ImageData, ImageError
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository import renders
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind, Session
from jl_teacher.services.chat import stream_reply
from jl_teacher.services.questions import QUESTIONS
from jl_teacher.services.titles import infer_title_from_message
from jl_teacher.web.cancellation import CANCELLED, keep_result
from jl_teacher.web.common import assistant, db
from jl_teacher.web.payloads import ChatEvent, DoneEvent, ErrorEvent, MessagePayload, message_payload, named
from jl_teacher.web.render import read_upload
from jl_teacher.web.responses import SESSION_NOT_FOUND, json_error, reject, require_session, solution, translated

logger = logging.getLogger(__name__)

bp = Blueprint("chat", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_MESSAGE_LENGTH = 4000
CHAT_CHANGED = Text("chat.changed")
EXTENSION_KEY = "jl_answered_questions"


class AnsweredQuestions:
    """The questions answered since the app was started, as (session id, message id). Use it with the lock.

    An answer can be requested again while the first request is still running, for example after a reload of the page.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ids: set[tuple[int, int]] = set()


def _check_kind(session_id: int, with_images: bool) -> Kind:
    """The kind of the session. Responds with an error if the session cannot take this message."""
    kind = Kind(require_session(session_id)["kind"])
    question = QUESTIONS.get(kind)
    if question is None:
        reject(404, SESSION_NOT_FOUND)
    if with_images and not question.with_images:
        reject(400, Text("chat.no_images"))
    if question.missing is not None and question.context(db(), session_id, assistant().languages) is None:
        reject(400, question.missing)
    return kind


def _line(event: ChatEvent) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


def _error(text: Text) -> ErrorEvent:
    return cast(ErrorEvent, {"type": "error", "message": translated(text)} | solution(text))


def _stored_message(session_id: int, message_id: int) -> MessagePayload:
    stored = message_repo.get_message(db(), session_id, message_id)
    if stored is None:
        raise RuntimeError(f"Message {message_id} was not stored")
    return message_payload(session_id, stored)


@bp.post("/messages")
def post_message(session_id: int) -> Response | tuple[Response, int]:
    """Send a chat message. Form fields: `content` (text) and, in Kanji sessions, `images` (up to MAX_ATTACHMENTS).

    Args:
        session_id: The id of the session.

    Returns:
        The answer as a stream of events, or an error as JSON.
    """
    content = request.form.get("content", "").strip()
    files = request.files.getlist("images")
    kind = _check_kind(session_id, bool(files))
    if not content and not files:
        return json_error(400, Text("error.empty_message"))
    if len(content) > MAX_MESSAGE_LENGTH:
        return json_error(400, Text("error.long_message", limit=MAX_MESSAGE_LENGTH))
    if len(files) > current_app.config["MAX_ATTACHMENTS"]:
        return json_error(400, Text("chat.too_many_images", limit=current_app.config["MAX_ATTACHMENTS"]))
    try:
        images: list[ImageData] = [read_upload(file) for file in files]
    except ImageError as exc:
        return json_error(400, exc.text)
    conn = db()
    image_ids = [renders.add_image(conn, session_id, image) for image in images]
    message_id = message_repo.add_message(conn, session_id, "user", content, image_ids)
    session_repo.touch_session(conn, session_id)
    conn.commit()
    return _answer_response(session_id, kind, message_id)


@bp.post("/messages/<int:message_id>/answer")
def repeat_question(session_id: int, message_id: int) -> Response | tuple[Response, int]:
    """Request the answer to a stored question again. Only for the last message of the chat.

    Args:
        session_id: The id of the session.
        message_id: The id of the message.

    Returns:
        The answer as a stream of events, or status 409 if the chat has changed.
    """
    kind = _check_kind(session_id, with_images=False)
    last = message_repo.list_messages(db(), session_id, limit=1)
    if [(message["id"], message["role"]) for message in last] != [(message_id, "user")]:
        return json_error(409, CHAT_CHANGED)
    return _answer_response(session_id, kind, message_id)


def _answer_response(session_id: int, kind: Kind, question_id: int) -> Response:
    answer = _answer(require_session(session_id), kind, _stored_message(session_id, question_id))
    return Response(stream_with_context(answer), mimetype="application/x-ndjson")


def _answer(session: Session, kind: Kind, question: MessagePayload) -> Iterator[str]:
    """Stream the answer to a stored question, then store it."""
    conn = db()
    session_id = session["id"]
    yield _line({"type": "user", "message": question, "session": named(session)})
    parts: list[str] = []
    try:
        for piece in stream_reply(conn, assistant(), session_id, kind):
            parts.append(piece)
            yield _line({"type": "delta", "text": piece})
    except LLMError as exc:
        yield _line(_error(exc.text))
        return
    answer = "".join(parts).strip()
    if not answer:
        logger.warning("Empty chat answer for session %d", session_id)
        yield _line(_error(Text("model.empty")))
        return
    yield _line(_store_answer(session_id, question, answer))


def _add_first_answer(session_id: int, question_id: int, answer: str) -> MessagePayload | None:
    """Store the answer. None if another request has already stored an answer to the same question."""
    answered = cast(AnsweredQuestions, current_app.extensions[EXTENSION_KEY])
    with answered.lock:
        if (session_id, question_id) in answered.ids:
            return None
        message = _stored_message(session_id, message_repo.add_message(db(), session_id, "assistant", answer))
        db().commit()  # before the name inference, because an open transaction blocks all other requests that write
        answered.ids.add((session_id, question_id))
    return message


def _store_answer(session_id: int, question: MessagePayload, answer: str) -> DoneEvent | ErrorEvent:
    """Store the answer and infer the session name if it has none. Returns the last stream event."""
    if not keep_result():
        return _error(CANCELLED)
    conn = db()
    deleted = _error(SESSION_NOT_FOUND)
    try:
        message = _add_first_answer(session_id, question["id"], answer)
    except sqlite3.IntegrityError:  # deleted while the answer was streamed
        return deleted
    if message is None:
        return _error(CHAT_CHANGED)
    infer_title_from_message(conn, assistant(), session_id, question["content"])
    conn.commit()
    session = session_repo.get_session(conn, session_id)
    return {"type": "done", "message": message, "session": named(session)} if session else deleted
