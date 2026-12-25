"""Conversation API: the learner says something and the partner answers."""

from flask import Blueprint, Response, abort, jsonify

from jl_teacher.llm.errors import LLMError
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import take_turn
from jl_teacher.web.common import db, json_body, json_error, llm, require_session, settings
from jl_teacher.web.payloads import session_payload

bp = Blueprint("conversation", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_TURN_LENGTH = 1000


@bp.post("/turns")
def post_turn(session_id: int) -> Response | tuple[Response, int]:
    """Say something and get the partner's answer. Body: `{"text": str}`. Nothing is stored if the model fails (502)."""
    require_session(session_id, Kind.CONVERSATION)
    raw = json_body().get("text")
    text = raw.strip() if isinstance(raw, str) else ""
    if not text:
        abort(400, description="The message is empty.")
    if len(text) > MAX_TURN_LENGTH:
        abort(400, description=f"The message must not be longer than {MAX_TURN_LENGTH} characters.")
    conn = db()
    try:
        take_turn(conn, llm(), settings(), session_id, text)
    except LLMError as exc:
        return json_error(502, str(exc))
    conn.commit()
    return jsonify(session_payload(session_id))
