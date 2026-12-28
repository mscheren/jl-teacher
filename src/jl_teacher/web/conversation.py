"""Conversation API: the learner says something and the partner answers."""

from flask import Blueprint, Response

from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import take_turn
from jl_teacher.web.common import assistant, db
from jl_teacher.web.payloads import commit_result
from jl_teacher.web.responses import json_body, json_error, reject, require_session

bp = Blueprint("conversation", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_TURN_LENGTH = 1000


@bp.post("/turns")
def post_turn(session_id: int) -> Response | tuple[Response, int]:
    """Say something and get the partner's answer. Body: `{"text": str}`.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload. If the model fails, status 502 and nothing is stored.
    """
    require_session(session_id, Kind.CONVERSATION)
    raw = json_body().get("text")
    text = raw.strip() if isinstance(raw, str) else ""
    if not text:
        reject(400, Text("error.empty_message"))
    if len(text) > MAX_TURN_LENGTH:
        reject(400, Text("error.long_message", limit=MAX_TURN_LENGTH))
    conn = db()
    try:
        take_turn(conn, assistant(), session_id, text)
    except LLMError as exc:
        return json_error(502, exc.text)
    return commit_result(session_id)
