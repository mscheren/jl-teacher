"""Dictionary API: search for a word by its description."""

from flask import Blueprint, Response

from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import lookups
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.lookup import Dictionaries, NotFoundError, look_up, set_session_lookup
from jl_teacher.web.common import db, dictionary, json_error, llm, read_text, require_session, settings
from jl_teacher.web.payloads import commit_result

bp = Blueprint("lookup", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_QUERY_LENGTH = 500
ALREADY_SEARCHED = "This session already has a word."


@bp.post("/lookup")
def post_query(session_id: int) -> Response | tuple[Response, int]:
    """Find the words for a description and store them as the only search of the session. Body: `{"text": str}`.

    Nothing is stored if no word fits (422) or the search fails (502).
    """
    require_session(session_id, Kind.DICTIONARY)
    query = read_text(MAX_QUERY_LENGTH)
    conn = db()
    if lookups.get_lookup(conn, session_id):
        return json_error(409, ALREADY_SEARCHED)
    try:
        result = look_up(llm(), Dictionaries(dictionary(), DefinitionDictionary()), settings(), query)
    except NotFoundError as exc:
        return json_error(422, str(exc))
    except LLMError as exc:
        return json_error(502, str(exc))
    if not set_session_lookup(conn, session_id, query, result):
        return json_error(409, ALREADY_SEARCHED)
    return commit_result(session_id)
