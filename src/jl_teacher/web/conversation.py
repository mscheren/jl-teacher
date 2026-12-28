"""Conversation API: the learner says something and the partner answers, until the conversation gets a summary."""

from flask import Blueprint, Response

from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import ConversationClosedError, take_turn
from jl_teacher.services.conversation_summary import (
    ConversationChangedError,
    NothingToSummarizeError,
    resume,
    wrap_up,
)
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
        The session as SessionPayload. Nothing is stored if the conversation is closed (409) or the model fails (502).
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
    except ConversationClosedError as exc:
        return json_error(409, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
    return commit_result(session_id)


@bp.post("/summary")
def post_summary(session_id: int) -> Response | tuple[Response, int]:
    """Close the conversation with a learning summary. An existing one is returned without a request to the model.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload. Nothing is stored if no message was understood (422), the conversation was
        changed meanwhile (409) or the model fails (502).
    """
    require_session(session_id, Kind.CONVERSATION)
    try:
        wrap_up(db(), assistant(), session_id)
    except NothingToSummarizeError as exc:
        return json_error(422, exc.text)
    except ConversationChangedError as exc:
        return json_error(409, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
    return commit_result(session_id)


@bp.delete("/summary")
def delete_summary(session_id: int) -> Response | tuple[Response, int]:
    """Delete the summary, so that the conversation can be continued.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload.
    """
    require_session(session_id, Kind.CONVERSATION)
    resume(db(), session_id)
    return commit_result(session_id)
