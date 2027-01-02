"""Conversation API: the learner says something and the partner answers, until the conversation gets a summary."""

from typing import cast

from flask import Blueprint, Response

from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import messages, summaries
from jl_teacher.repository.messages import AskedHelp
from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.validation import check_help
from jl_teacher.services.conversation import ConversationClosedError, take_turn
from jl_teacher.services.conversation_summary import (
    ConversationChangedError,
    NothingToSummarizeError,
    resume,
    wrap_up,
)
from jl_teacher.services.suggestions import AMOUNT, MAX_SENTENCE_LENGTH
from jl_teacher.text import clean_text
from jl_teacher.web.common import assistant, db
from jl_teacher.web.payloads import commit_result
from jl_teacher.web.responses import json_body, json_error, read_flag, reject, require_session

bp = Blueprint("conversation", __name__, url_prefix="/api/sessions/<int:session_id>")

MAX_TURN_LENGTH = 1000


def _read_asked(raw: object) -> AskedHelp | None:
    """The help of the Answer Assistant from the body of a request. Anything unexpected is rejected with status 400."""
    if raw is None:
        return None
    try:
        asked = cast(AskedHelp, check_help({"asked": raw})["asked"])
    except ValueError:
        reject(400, Text("error.request", status=400))
    suggestions, wish = asked["suggestions"], clean_text(asked["wish"])
    is_too_long = len(wish) > MAX_TURN_LENGTH or any(len(sentence) > MAX_SENTENCE_LENGTH for sentence in suggestions)
    if is_too_long or len(suggestions) > AMOUNT or bool(wish) != (asked["kind"] == "describe"):
        reject(400, Text("error.request", status=400))
    return {"kind": asked["kind"], "wish": wish, "suggestions": suggestions, "chosen": asked["chosen"]}


@bp.post("/turns")
def post_turn(session_id: int) -> Response | tuple[Response, int]:
    """Say something and get the partner's answer. Body: `{"text": str, "asked": AskedHelp | null}`.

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
    asked = _read_asked(json_body().get("asked"))
    conn = db()
    try:
        take_turn(conn, assistant(), session_id, text, asked)
    except ConversationClosedError as exc:
        return json_error(409, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
    return commit_result(session_id)


@bp.put("/messages/<int:message_id>")
def put_message(session_id: int, message_id: int) -> Response | tuple[Response, int]:
    """Mark a message of the learner as misheard or take it back. Body: `{"is_misheard": bool}`.

    Args:
        session_id: The id of the session.
        message_id: The id of the message.

    Returns:
        The session as SessionPayload, or status 404 without such a message.
    """
    require_session(session_id, Kind.CONVERSATION)
    if not messages.set_misheard(db(), session_id, message_id, read_flag("is_misheard")):
        reject(404, Text("conversation.no_message"))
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


@bp.put("/summary/corrections/<int:index>")
def put_summary_correction(session_id: int, index: int) -> Response | tuple[Response, int]:
    """Mark a correction of the summary as wrong or take it back. Body: `{"is_rejected": bool}`.

    Args:
        session_id: The id of the session.
        index: The position in the corrections.

    Returns:
        The session as SessionPayload, or status 404 without such a correction.
    """
    require_session(session_id, Kind.CONVERSATION)
    if not summaries.set_rejected(db(), session_id, index, read_flag("is_rejected")):
        reject(404, Text("error.no_address"))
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
