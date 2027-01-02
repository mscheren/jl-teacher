"""Dictionary API: search for a word by its description."""

from flask import Blueprint, Response

from jl_teacher.catalogue import Text
from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import lookups
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.lookup import Dictionaries, NotFoundError, look_up, reject_entry, set_session_lookup
from jl_teacher.web.common import assistant, db, dictionary
from jl_teacher.web.payloads import commit_result
from jl_teacher.web.responses import json_error, read_flag, read_text, reject, require_session

bp = Blueprint("lookup", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_QUERY_LENGTH = 500
ALREADY_SEARCHED = Text("dictionary.exists")


@bp.post("/lookup")
def post_query(session_id: int) -> Response | tuple[Response, int]:
    """Find the words for a description and store them as the only search of the session. Body: `{"text": str}`.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload. Nothing is stored if the session has a search already (409), if no word
        fits (422) or if the search fails (502).
    """
    require_session(session_id, Kind.DICTIONARY)
    query = read_text(MAX_QUERY_LENGTH)
    conn = db()
    if lookups.get_lookup(conn, session_id):
        return json_error(409, ALREADY_SEARCHED)
    try:
        result = look_up(assistant(), Dictionaries(dictionary(), DefinitionDictionary()), query)
    except NotFoundError as exc:
        return json_error(422, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
    if not set_session_lookup(conn, session_id, query, result):
        return json_error(409, ALREADY_SEARCHED)
    return commit_result(session_id)


@bp.put("/lookup/entries/<int:index>")
def put_entry(session_id: int, index: int) -> Response | tuple[Response, int]:
    """Mark an entry as the wrong word or take it back. Body: `{"is_rejected": bool}`.

    Args:
        session_id: The id of the session.
        index: The position in the entries.

    Returns:
        The session as SessionPayload, or status 404 without such an entry.
    """
    require_session(session_id, Kind.DICTIONARY)
    if not reject_entry(db(), session_id, index, read_flag("is_rejected")):
        reject(404, Text("error.no_address"))
    return commit_result(session_id)
