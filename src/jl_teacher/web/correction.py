"""Correction API: correct the text of a session."""

from flask import Blueprint, Response

from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import corrections
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.correction import NotJapaneseError, set_session_correction
from jl_teacher.web.common import assistant, db
from jl_teacher.web.payloads import commit_result
from jl_teacher.web.responses import json_error, read_text, require_session

bp = Blueprint("correction", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_TEXT_LENGTH = 2000
ALREADY_CORRECTED = Text("correction.exists")


@bp.post("/correction")
def post_text(session_id: int) -> Response | tuple[Response, int]:
    """Correct a text and store it as the only text of the session. Body: `{"text": str}`.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload. Nothing is stored if the session has a text already (409), if the text is
        not Japanese (422) or if the correction fails (502).
    """
    require_session(session_id, Kind.CORRECTION)
    text = read_text(MAX_TEXT_LENGTH)
    conn = db()
    if corrections.get_correction(conn, session_id):
        return json_error(409, ALREADY_CORRECTED)
    try:
        stored = set_session_correction(conn, assistant(), session_id, text)
    except NotJapaneseError as exc:
        return json_error(422, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
    if not stored:
        return json_error(409, ALREADY_CORRECTED)
    return commit_result(session_id)
