"""Conversation partner: role play in a situation that the model infers from what the learner says."""

import logging
import sqlite3

from jl_teacher.catalogue import Text, UserError
from jl_teacher.kana import contains_japanese, is_japanese_text
from jl_teacher.llm.assistant import Assistant, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.messages import history, user
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.repository import conversations, sessions, summaries
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.messages import AskedHelp
from jl_teacher.services.titles import apply_title

logger = logging.getLogger(__name__)

NOT_UNDERSTOOD = "すみません、よく分かりません。日本語でお願いします。"
TURN = Task(
    prompt="conversation/turn",
    function="conversation",
    schema=ConversationTurn,
    temperature=0.4,  # some variety, higher values lead to wrong Japanese
)


class ConversationClosedError(UserError):
    """The conversation has a summary, so nothing can be said."""


def check_open(conn: sqlite3.Connection, session_id: int) -> None:
    """Make sure that the conversation can be continued.

    Args:
        conn: The database connection.
        session_id: The conversation.

    Raises:
        ConversationClosedError: If it has a summary.
    """
    if summaries.get_summary(conn, session_id):
        raise ConversationClosedError(Text("conversation.closed"))


def _is_usable(turn: ConversationTurn) -> bool:
    situation = (turn.scenario, turn.learner_role, turn.partner_role)
    return is_japanese_text(turn.reply) and all(contains_japanese(value) for value in situation)


def _request_turn(
    conn: sqlite3.Connection, assistant: Assistant, session_id: int, text: str
) -> ConversationTurn | None:
    """The partner's turn, or None if the learner was not understood. An unusable answer is requested once more."""
    situation = conversations.get_situation(conn, session_id)
    earlier = message_repo.recent_messages(conn, session_id, assistant.settings.conversation_history_limit)
    messages = [*history(earlier), user(text)]
    for _ in range(2):
        turn = assistant.ask(TURN, messages, situation=situation)
        if not turn.understood:
            return None
        if _is_usable(turn):
            return turn
        logger.warning("Conversation turn is not in Japanese or incomplete: %s", turn)
    raise LLMError(Text("conversation.not_usable"))


def take_turn(
    conn: sqlite3.Connection, assistant: Assistant, session_id: int, text: str, asked: AskedHelp | None = None
) -> None:
    """Store the learner's message and the partner's answer. The caller commits.

    Text that is not Japanese is answered with NOT_UNDERSTOOD. The first situation becomes the name of the session.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
        session_id: The id of the session.
        text: What the learner said.
        asked: The help of the Answer Assistant for this text.

    Raises:
        ConversationClosedError: If the conversation is closed, also if this happened during the request. The caller
            rolls back.
        LLMError: If the request to the model fails or gives no usable answer. Nothing is stored.
    """
    check_open(conn, session_id)
    turn = _request_turn(conn, assistant, session_id, text) if contains_japanese(text) else None
    message_id = message_repo.add_message(conn, session_id, "user", text)
    check_open(conn, session_id)  # again, because no other connection can write after the first change
    if asked:
        message_repo.set_help(conn, message_id, {"asked": asked})
    message_repo.add_message(conn, session_id, "assistant", turn.reply.strip() if turn else NOT_UNDERSTOOD)
    if turn:
        conversations.set_situation(
            conn, session_id, turn.scenario.strip(), turn.learner_role.strip(), turn.partner_role.strip()
        )
        apply_title(conn, session_id, turn.scenario)
    sessions.touch_session(conn, session_id)
