"""Chat API for Kanji and correction sessions: store the user's message and stream the assistant's answer as NDJSON.

Stream events (one JSON object per line):
    {"type": "user", "message": {...}}        the stored user message
    {"type": "delta", "text": str}            a piece of the answer
    {"type": "done", "message": {...}, "session": {...}}   the stored answer and the (possibly renamed) session
    {"type": "error", "message": str}         the answer failed or was cancelled (the user message stays), or the
                                              session was deleted
"""

import json
import logging
import sqlite3
from collections.abc import Iterator
from typing import Any

from flask import Blueprint, Response, abort, current_app, request, stream_with_context

from jl_teacher.images import ImageData, ImageError
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import corrections, renders
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.chat import stream_reply
from jl_teacher.services.titles import infer_title_from_message
from jl_teacher.web.cancellation import CANCELLED, keep_result
from jl_teacher.web.common import SESSION_NOT_FOUND, db, json_error, llm, require_session, settings
from jl_teacher.web.payloads import message_payload
from jl_teacher.web.render import read_upload

logger = logging.getLogger(__name__)

bp = Blueprint("chat", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_MESSAGE_LENGTH = 4000


def _check_kind(session_id: int, with_images: bool) -> Kind:
    """The kind of the session. Responds with an error if the session cannot take this message."""
    kind = Kind(require_session(session_id)["kind"])
    if kind == Kind.CONVERSATION:
        abort(404, description=SESSION_NOT_FOUND)
    if kind == Kind.CORRECTION and with_images:
        abort(400, description="Images cannot be attached here.")
    if kind == Kind.CORRECTION and corrections.get_correction(db(), session_id) is None:
        abort(400, description="There is no corrected text yet.")
    return kind


def _event(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def _stored_message(session_id: int, message_id: int) -> dict[str, Any]:
    stored = message_repo.get_message(db(), session_id, message_id)
    if stored is None:
        raise RuntimeError(f"Message {message_id} was not stored")
    return message_payload(session_id, stored)


@bp.post("/messages")
def post_message(session_id: int) -> Response | tuple[Response, int]:
    """Send a chat message. Form fields: `content` (text) and, in Kanji sessions, `images` (up to MAX_ATTACHMENTS)."""
    content = request.form.get("content", "").strip()
    files = request.files.getlist("images")
    kind = _check_kind(session_id, bool(files))
    if not content and not files:
        return json_error(400, "The message is empty.")
    if len(content) > MAX_MESSAGE_LENGTH:
        return json_error(400, f"The message must not be longer than {MAX_MESSAGE_LENGTH} characters.")
    if len(files) > current_app.config["MAX_ATTACHMENTS"]:
        return json_error(400, f"At most {current_app.config['MAX_ATTACHMENTS']} images per message.")
    try:
        images: list[ImageData] = [read_upload(file) for file in files]
    except ImageError as exc:
        return json_error(400, str(exc))
    conn = db()
    image_ids = [renders.add_image(conn, session_id, image) for image in images]
    message_id = message_repo.add_message(conn, session_id, "user", content, image_ids)
    session_repo.touch_session(conn, session_id)
    conn.commit()
    user_message = _stored_message(session_id, message_id)
    answer = _answer(session_id, kind, content, user_message)
    return Response(stream_with_context(answer), mimetype="application/x-ndjson")


def _answer(session_id: int, kind: Kind, content: str, user_message: dict[str, Any]) -> Iterator[str]:
    """Stream the answer, then store it."""
    conn = db()
    yield _event({"type": "user", "message": user_message})
    parts: list[str] = []
    try:
        for piece in stream_reply(conn, llm(), settings(), session_id, kind):
            parts.append(piece)
            yield _event({"type": "delta", "text": piece})
    except LLMError as exc:
        yield _event({"type": "error", "message": str(exc)})
        return
    answer = "".join(parts).strip()
    if not answer:
        logger.warning("Empty chat answer for session %d", session_id)
        yield _event({"type": "error", "message": "The model returned an empty answer."})
        return
    yield _event(_store_answer(session_id, content, answer))


def _store_answer(session_id: int, question: str, answer: str) -> dict[str, Any]:
    """Store the answer and infer the session name if it is still the placeholder. Returns the last stream event."""
    if not keep_result():
        return {"type": "error", "message": CANCELLED}
    conn = db()
    deleted = {"type": "error", "message": SESSION_NOT_FOUND}
    try:
        message_id = message_repo.add_message(conn, session_id, "assistant", answer)
    except sqlite3.IntegrityError:  # deleted while the answer was streamed
        return deleted
    message = _stored_message(session_id, message_id)
    conn.commit()  # before the name inference, because an open transaction blocks all other requests that write
    infer_title_from_message(conn, llm(), settings(), session_id, question)
    conn.commit()
    session = session_repo.get_session(conn, session_id)
    return {"type": "done", "message": message, "session": session} if session else deleted
