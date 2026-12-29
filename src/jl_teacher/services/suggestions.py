"""Answer Assistant: suggests what the learner can say next in a conversation. Nothing is stored."""

import json
import re
import sqlite3
from typing import Literal, TypedDict

from jl_teacher.catalogue import Text, UserError
from jl_teacher.kana import is_only_japanese, spoken_form
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import OutputLanguage
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.suggestions import AnswerSuggestions
from jl_teacher.repository import conversations, messages
from jl_teacher.services.conversation import check_open
from jl_teacher.services.transcript import as_material, understood_lines

SUGGESTIONS = Task(
    prompt="conversation/suggestions",
    function="conversation",
    schema=AnswerSuggestions,
    retry="conversation/suggestions_retry",
    temperature=0.4,  # the same description can give other sentences
)
AMOUNT = 3
MIN_AMOUNT = 2  # fewer are requested again
MAX_SENTENCE_LENGTH = 200
NOT_SPOKEN = re.compile(r"[\n()（）\[\]【】*]|^[^\s、。]{1,10}[:：]")  # readings, Markdown, name of the speaker

# What the learner needs: words for a description, an idea, or a way to ask about the partner's last line
type HelpKind = Literal["describe", "ideas", "not_understood"]


class Suggestion(TypedDict):
    """A sentence for the learner."""

    sentence: str
    note: str  # meaning and tone, empty if the model gave no usable one


class NoSuggestionsError(UserError):
    """The request does not contain what suggestions need."""


def _is_usable(sentence: str) -> bool:
    return len(sentence) <= MAX_SENTENCE_LENGTH and not NOT_SPOKEN.search(sentence) and is_only_japanese(sentence)


def _review(language: OutputLanguage, answer: AnswerSuggestions) -> Review[list[Suggestion]]:
    """Leave out sentences that are not usable or repeated, and notes in another language."""
    chosen: dict[str, Suggestion] = {}
    for item in answer.suggestions:
        sentence, note = item.sentence.strip(), item.note.strip()
        if _is_usable(sentence):
            suggestion: Suggestion = {"sentence": sentence, "note": note if language.accepts(note) else ""}
            chosen.setdefault(spoken_form(sentence), suggestion)
    result = list(chosen.values())[:AMOUNT]
    problem = None
    if len(result) < MIN_AMOUNT:
        problem = f"it needs {AMOUNT} different sentences, each short and completely in Japanese without Latin letters."
    return Review(result or None, problem, len(result))


def suggest(
    conn: sqlite3.Connection, assistant: Assistant, session_id: int | None, kind: HelpKind, description: str
) -> list[Suggestion]:
    """Suggest sentences for the learner's next answer.

    Args:
        conn: The database connection.
        assistant: Sends the requests.
        session_id: The conversation, None before the first message.
        kind: What the learner needs.
        description: What the learner wants to say, in any language. Only used for `describe`.

    Returns:
        One to `AMOUNT` suggestions.

    Raises:
        ConversationClosedError: If the conversation is closed.
        NoSuggestionsError: If the description cannot be understood, or if there is no line of the partner to ask about.
        LLMError: If the request to the model fails or gives no usable answer.
    """
    situation, lines = None, []
    if session_id is not None:
        check_open(conn, session_id)
        situation = conversations.get_situation(conn, session_id)
        limit = assistant.settings.conversation_history_limit
        lines = understood_lines(messages.recent_messages(conn, session_id, limit))
    if kind == "not_understood" and not lines:
        raise NoSuggestionsError(Text("suggestion.nothing_said"))
    content: dict[str, object] = {"conversation": as_material(lines)}
    if kind == "describe":
        content["description"] = description
    request = [user(json.dumps(content, ensure_ascii=False))]
    values = {"kind": kind, "situation": situation, "amount": AMOUNT}
    answer = assistant.ask(SUGGESTIONS, request, **values)
    if kind == "describe" and not answer.understood:
        raise NoSuggestionsError(Text("suggestion.no_intention"))
    language = assistant.languages.explanation
    result = assistant.checked(SUGGESTIONS, request, answer, lambda item: _review(language, item), **values)
    if result is None:
        raise LLMError(Text("conversation.not_usable"))
    return result
