"""Correction API: correct the text of a session."""

from flask import Blueprint, Response, abort, jsonify

from jl_teacher.llm.client import LLMError
from jl_teacher.repository import corrections
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.correction import NotJapaneseError, clean_text, set_session_correction
from jl_teacher.web.common import db, json_body, json_error, llm, require_session, settings
from jl_teacher.web.payloads import session_payload

bp = Blueprint("correction", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_TEXT_LENGTH = 2000
ALREADY_CORRECTED = "This analysis already has a text."


def _read_text() -> str:
    """The text of the request. Responds with an error if it is missing or too long."""
    raw = json_body().get("text")
    text = clean_text(raw) if isinstance(raw, str) else ""
    if not text:
        abort(400, description="The text is empty.")
    if len(text) > MAX_TEXT_LENGTH:
        abort(400, description=f"The text must not be longer than {MAX_TEXT_LENGTH} characters.")
    return text


@bp.post("/correction")
def post_text(session_id: int) -> Response | tuple[Response, int]:
    """Correct a text and store it as the only text of the session. Body: `{"text": str}`.

    Nothing is stored if the text is not Japanese (422) or the correction fails (502).
    """
    require_session(session_id, Kind.CORRECTION)
    text = _read_text()
    conn = db()
    if corrections.get_correction(conn, session_id):
        return json_error(409, ALREADY_CORRECTED)
    try:
        stored = set_session_correction(conn, llm(), settings(), session_id, text)
    except NotJapaneseError as exc:
        return json_error(422, str(exc))
    except LLMError as exc:
        return json_error(502, str(exc))
    if not stored:
        return json_error(409, ALREADY_CORRECTED)
    conn.commit()
    return jsonify(session_payload(session_id))
