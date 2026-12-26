"""Conversation partner: role play in a situation that the model infers from what the learner says."""

import logging
import sqlite3

from jl_teacher.config import Settings
from jl_teacher.kana import contains_japanese, is_japanese_text
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.prompts.conversation import CONVERSATION_SYSTEM, CURRENT_SITUATION, NEW_SITUATION
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.repository import conversations, sessions
from jl_teacher.repository import messages as message_repo
from jl_teacher.services.titles import apply_title

logger = logging.getLogger(__name__)

NOT_UNDERSTOOD = "すみません、よく分かりません。日本語でお願いします。"
TEMPERATURE = 0.4  # some variety; higher values lead to wrong Japanese


def _is_usable(turn: ConversationTurn) -> bool:
    situation = (turn.scenario, turn.learner_role, turn.partner_role)
    return is_japanese_text(turn.reply) and all(contains_japanese(value) for value in situation)


def _request_turn(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, session_id: int, text: str
) -> ConversationTurn | None:
    """The partner's turn, or None if the learner was not understood. An unusable answer is requested once more."""
    situation = conversations.get_situation(conn, session_id)
    context = CURRENT_SITUATION.format(**situation) if situation else NEW_SITUATION
    history = message_repo.recent_messages(conn, session_id, settings.conversation_history_limit)
    messages = [
        {"role": "system", "content": CONVERSATION_SYSTEM.format(situation=context)},
        *({"role": message["role"], "content": message["content"]} for message in history),
        {"role": "user", "content": text},
    ]
    for _ in range(2):
        turn = llm.parse(
            settings.model_conversation,
            messages,
            ConversationTurn,
            settings.reasoning_effort_conversation,
            temperature=TEMPERATURE,
        )
        if not turn.understood:
            return None
        if _is_usable(turn):
            return turn
        logger.warning("Conversation turn is not in Japanese or incomplete: %s", turn)
    raise LLMError("The model returned no usable answer. Please try again.")


def take_turn(conn: sqlite3.Connection, llm: LLMClient, settings: Settings, session_id: int, text: str) -> None:
    """Store the learner's message and the partner's answer. The caller commits.

    Text that is not Japanese is answered with NOT_UNDERSTOOD. The first situation becomes the name of the session.

    Raises:
        LLMError: If the request to the model fails or gives no usable answer. Nothing is stored.
    """
    turn = _request_turn(conn, llm, settings, session_id, text) if contains_japanese(text) else None
    message_repo.add_message(conn, session_id, "user", text)
    message_repo.add_message(conn, session_id, "assistant", turn.reply.strip() if turn else NOT_UNDERSTOOD)
    if turn:
        conversations.set_situation(
            conn, session_id, turn.scenario.strip(), turn.learner_role.strip(), turn.partner_role.strip()
        )
        apply_title(conn, session_id, turn.scenario)
    sessions.touch_session(conn, session_id)
