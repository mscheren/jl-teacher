"""Answer Assistant API: suggestions for what the learner says next."""

from typing import cast, get_args

from flask import Blueprint, Response, jsonify

from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository.messages import HelpKind
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import ConversationClosedError
from jl_teacher.services.suggestions import NoSuggestionsError, suggest
from jl_teacher.web.common import assistant, db
from jl_teacher.web.conversation import MAX_TURN_LENGTH
from jl_teacher.web.responses import json_body, json_error, read_text, reject, require_session

bp = Blueprint("suggestions", __name__, url_prefix="/api")

KINDS = get_args(HelpKind.__value__)


@bp.post("/suggestions")
def post_request() -> Response | tuple[Response, int]:
    """Suggest sentences for the next answer.

    Body: `{"session_id": int | null, "kind": HelpKind, "text": str}`. The session is not part of the address, because
    the request does not change it and must not delay its synchronization. `text` is only needed for `describe`.

    Returns:
        `{"suggestions": Suggestion[]}`. Errors: status 409 if the conversation is closed, 422 if the text does not show
        what the learner wants to say or the partner has not said anything to ask about, 502 if the model fails.
    """
    body = json_body()
    session_id, kind = body.get("session_id"), body.get("kind")
    if kind not in KINDS or isinstance(session_id, bool) or not isinstance(session_id, int | None):
        reject(400, Text("error.request", status=400))
    if session_id is not None:
        require_session(session_id, Kind.CONVERSATION)
    text = read_text(MAX_TURN_LENGTH) if kind == "describe" else ""
    try:
        return jsonify({"suggestions": suggest(db(), assistant(), session_id, cast(HelpKind, kind), text)})
    except ConversationClosedError as exc:
        return json_error(409, exc.text)
    except NoSuggestionsError as exc:
        return json_error(422, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
