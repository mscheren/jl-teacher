"""JSON shapes of sessions with their content and messages for the UI."""

from typing import Any, assert_never

from flask import Response, jsonify

from jl_teacher.repository import conversations, corrections, renders
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.sessions import Kind
from jl_teacher.web.cancellation import CANCELLED, keep_result
from jl_teacher.web.common import db, json_error, require_session


def image_url(session_id: int, image_id: int) -> str:
    """URL under which an image of the session is served."""
    return f"/api/sessions/{session_id}/images/{image_id}"


def render_payload(session_id: int) -> dict[str, Any] | None:
    """The render of the session: the recognition result plus the image URL."""
    render = renders.get_render(db(), session_id)
    if render is None:
        return None
    return {**render["result"], "image_url": image_url(session_id, render["image_id"])}


def message_payload(session_id: int, message: dict[str, Any]) -> dict[str, Any]:
    """A message with attachment URLs instead of ids."""
    return {
        "id": message["id"],
        "role": message["role"],
        "content": message["content"],
        "created_at": message["created_at"],
        "images": [image_url(session_id, image_id) for image_id in message["image_ids"]],
    }


def session_payload(session_id: int) -> dict[str, Any]:
    """Everything the UI shows for one session: `session`, `messages` and the content of its kind."""
    session = require_session(session_id)
    messages = message_repo.list_messages(db(), session_id)
    payload: dict[str, Any] = {"session": session, "messages": [message_payload(session_id, m) for m in messages]}
    match kind := Kind(session["kind"]):
        case Kind.KANJI:
            payload["render"] = render_payload(session_id)
        case Kind.CORRECTION:
            correction = corrections.get_correction(db(), session_id)
            payload["correction"] = correction and correction["result"]
        case Kind.CONVERSATION:
            payload["situation"] = conversations.get_situation(db(), session_id)
        case _:
            assert_never(kind)
    return payload


def commit_result(session_id: int) -> Response | tuple[Response, int]:
    """Commit the changes of the request and return the session. If it was cancelled, nothing is stored."""
    if not keep_result():
        return json_error(409, CANCELLED)
    db().commit()
    return jsonify(session_payload(session_id))
