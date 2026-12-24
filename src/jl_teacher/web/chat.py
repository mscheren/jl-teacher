"""Chat API: store the user's message and stream the assistant's answer as NDJSON.

Stream events (one JSON object per line):
    {"type": "user", "message": {...}}        the stored user message
    {"type": "delta", "text": str}            a piece of the answer
    {"type": "done", "message": {...}, "session": {...}}   the stored answer and the (possibly renamed) session
    {"type": "error", "message": str}         the answer failed; the user message stays stored
"""

import json
import logging
from collections.abc import Iterator
from typing import Any

from flask import Blueprint, Response, current_app, request, stream_with_context

from jl_teacher.images import ImageData, ImageError
from jl_teacher.llm.client import LLMError
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository import renders
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.chat import stream_reply
from jl_teacher.services.titles import infer_title_from_message
from jl_teacher.web.common import db, json_error, llm, require_session, settings
from jl_teacher.web.payloads import message_payload
from jl_teacher.web.render import read_upload

logger = logging.getLogger(__name__)

bp = Blueprint("chat", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_MESSAGE_LENGTH = 4000


def _event(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def _stored_message(session_id: int, message_id: int) -> dict[str, Any]:
    stored = message_repo.get_message(db(), session_id, message_id)
    if stored is None:
        raise RuntimeError(f"Message {message_id} was not stored")
    return message_payload(session_id, stored)


@bp.post("/messages")
def post_message(session_id: int) -> Response | tuple[Response, int]:
    """Send a chat message. Form fields: `content` (text) and `images` (0 to MAX_ATTACHMENTS files)."""
    require_session(session_id, Kind.KANJI)
    content = request.form.get("content", "").strip()
    files = request.files.getlist("images")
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
    return Response(stream_with_context(_answer(session_id, content, user_message)), mimetype="application/x-ndjson")


def _answer(session_id: int, content: str, user_message: dict[str, Any]) -> Iterator[str]:
    """Stream the answer, then store it and infer the session name if it is still the placeholder."""
    conn = db()
    yield _event({"type": "user", "message": user_message})
    parts: list[str] = []
    try:
        for piece in stream_reply(conn, llm(), settings(), session_id):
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
    message_id = message_repo.add_message(conn, session_id, "assistant", answer)
    infer_title_from_message(conn, llm(), settings(), session_id, content)
    conn.commit()
    yield _event(
        {
            "type": "done",
            "message": _stored_message(session_id, message_id),
            "session": session_repo.get_session(conn, session_id),
        }
    )
