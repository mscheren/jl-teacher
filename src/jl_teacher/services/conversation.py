"""Conversation partner: role play in a situation that the model infers from what the learner says."""

import sqlite3
from dataclasses import replace
from functools import partial
from typing import NamedTuple

from jl_teacher.catalogue import Text, UserError
from jl_teacher.kana import contains_chinese, contains_foreign_words, contains_japanese, is_japanese_text, is_kana
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import LanguagePolicy
from jl_teacher.llm.messages import history, user
from jl_teacher.llm.schemas.conversation import (
    AssistedTurn,
    ConversationTurn,
    ParaphrasedTurn,
    TranslatedTurn,
)
from jl_teacher.repository import conversations, sessions, summaries
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.messages import NOT_UNDERSTOOD, AskedHelp, MessageHelp
from jl_teacher.services.level_check import kanji_problem, usable_translation
from jl_teacher.services.titles import apply_title

TURN = Task(
    prompt="conversation/turn",
    function="conversation",
    schema=ConversationTurn,
    retry="conversation/turn_retry",
    temperature=0.4,  # some variety, higher values lead to wrong Japanese
)
MAX_REPLIES = 3


class ConversationClosedError(UserError):
    """The conversation has a summary, so nothing can be said."""


class _Answer(NamedTuple):
    turn: ConversationTurn | None  # None: the learner was not understood
    help: MessageHelp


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


def _task(assistant: Assistant) -> Task[ConversationTurn]:
    """The request with the help that the level needs."""
    schema: type[ConversationTurn] = ConversationTurn
    if assistant.level.replies:
        schema = TranslatedTurn if assistant.languages.translation else AssistedTurn
    elif assistant.level.help == "paraphrase":
        schema = ParaphrasedTurn
    return replace(TURN, schema=schema)


def _is_japanese(message: str) -> bool:
    """Whether a message of the learner is Japanese. With Kana it can contain a mistyped Chinese character."""
    return any(map(is_kana, message)) or (contains_japanese(message) and not contains_chinese(message))


def _is_phrase(text: str) -> bool:
    """Whether a text is Japanese. Also true for single words without Kana."""
    return contains_japanese(text) and not contains_foreign_words(text) and not contains_chinese(text)


def _not_understood(assistant: Assistant, text: str, turn: ConversationTurn) -> Review[_Answer]:
    """The review of a message that gets no reply, only how to say it if it is in another language."""
    if not isinstance(turn, AssistedTurn):
        return Review(_Answer(None, {}))
    how_to_say, problem = turn.how_to_say.strip(), None
    if _is_phrase(how_to_say):
        found: MessageHelp = {"how_to_say": how_to_say}
        problem = kanji_problem(assistant.level, [how_to_say])
    else:
        found = {}
        if not any(map(is_kana, text)) and any(map(str.isalpha, text)):  # without Kana it can be Chinese
            problem = "how_to_say must contain the learner's message in Japanese."
    return Review(_Answer(None, found), problem, -1 if problem else 0)


def _help(turn: ConversationTurn, languages: LanguagePolicy) -> MessageHelp:
    """The usable parts of the help."""
    found: MessageHelp = {}
    if isinstance(turn, TranslatedTurn) and (translation := usable_translation(languages, turn.translation)):
        found["translation"] = translation
    if isinstance(turn, ParaphrasedTurn) and is_japanese_text(turn.paraphrase):
        found["paraphrase"] = turn.paraphrase.strip()
    if isinstance(turn, AssistedTurn):
        if replies := [reply.strip() for reply in turn.replies if _is_phrase(reply)][:MAX_REPLIES]:
            found["replies"] = replies
    return found


def _review(assistant: Assistant, text: str, said: str, turn: ConversationTurn) -> Review[_Answer]:
    """Check the answer to `text`. `said` contains everything from the learner, who knows these Kanji, and the name."""
    if not turn.understood or not _is_japanese(text):
        return _not_understood(assistant, text, turn)
    situation = (turn.scenario, turn.learner_role, turn.partner_role)
    if not is_japanese_text(turn.reply) or not all(map(contains_japanese, situation)):
        return Review(None, "scenario, both roles and the reply must be written in Japanese.", -2)
    found = _help(turn, assistant.languages)
    problems = []
    if isinstance(turn, TranslatedTurn) and "translation" not in found and assistant.languages.translation:
        problems.append(f"the translation must be written in {assistant.languages.translation.name}.")
    if isinstance(turn, ParaphrasedTurn) and "paraphrase" not in found:
        problems.append("the paraphrase must be written in Japanese.")
    texts = [turn.reply, found.get("paraphrase", ""), *found.get("replies", [])]
    if problem := kanji_problem(assistant.level, texts, said):
        problems.append(problem)
    # At most two problems, so that every usable reply counts more than a message that was not understood
    return Review(_Answer(turn, found), " ".join(problems) or None, 3 - len(problems))


def _request_turn(conn: sqlite3.Connection, assistant: Assistant, session_id: int, text: str) -> _Answer:
    """The partner's turn. An answer with a problem is requested once more."""
    situation = conversations.get_situation(conn, session_id)
    earlier = message_repo.recent_messages(conn, session_id, assistant.settings.conversation_history_limit)
    request = [*history(earlier), user(text)]
    said = "".join(
        [
            assistant.settings.learner.name,
            text,
            *(message["content"] for message in earlier if message["role"] == "user"),
        ]
    )
    task = _task(assistant)
    answer = assistant.ask(task, request, situation=situation)
    result = assistant.checked(task, request, answer, partial(_review, assistant, text, said), situation=situation)
    if result is None:
        raise LLMError(Text("conversation.not_usable"))
    return result


def take_turn(
    conn: sqlite3.Connection, assistant: Assistant, session_id: int, text: str, asked: AskedHelp | None = None
) -> None:
    """Store the learner's message and the partner's answer. The caller commits.

    Text that is not Japanese is answered with NOT_UNDERSTOOD, at lower levels together with how to say it. The first
    situation becomes the name of the session.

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
    is_requested = contains_japanese(text) or assistant.level.replies is not None
    turn, found = _request_turn(conn, assistant, session_id, text) if is_requested else _Answer(None, {})
    message_id = message_repo.add_message(conn, session_id, "user", text)
    check_open(conn, session_id)  # again, because no other connection can write after the first change
    if asked:
        message_repo.set_help(conn, message_id, {"asked": asked})
    reply = turn.reply.strip() if turn else NOT_UNDERSTOOD
    answer_id = message_repo.add_message(conn, session_id, "assistant", reply)
    if found:
        message_repo.set_help(conn, answer_id, found)
    if turn:
        conversations.set_situation(
            conn, session_id, turn.scenario.strip(), turn.learner_role.strip(), turn.partner_role.strip()
        )
        apply_title(conn, session_id, turn.scenario)
    sessions.touch_session(conn, session_id)
