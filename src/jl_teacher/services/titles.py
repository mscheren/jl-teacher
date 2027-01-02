"""Session names: placeholders and the inference from the first content."""

import logging
import sqlite3

from jl_teacher.catalogue import Text
from jl_teacher.kana import is_kana, is_kanji
from jl_teacher.llm.assistant import Assistant, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.kanji import SessionTitle
from jl_teacher.repository import sessions
from jl_teacher.repository.renders import Word
from jl_teacher.repository.sessions import Kind

logger = logging.getLogger(__name__)

TITLE = Task(prompt="kanji/title", function="chat", schema=SessionTitle, has_effort=False)

# Shown for sessions without a name
PLACEHOLDER_NAMES = {
    Kind.KANJI: Text("kanji.new"),
    Kind.CORRECTION: Text("correction.new"),
    Kind.CONVERSATION: Text("conversation.new"),
    Kind.DICTIONARY: Text("dictionary.new"),
    Kind.IMPRESSION: Text("impression.new"),
    Kind.POINT: Text("focus.title"),
}

QUOTES = "\"'`「」『』"
TEXT_TITLE_LENGTH = 31  # characters of a text used as the name of its session


def clean_title(raw: str) -> str | None:
    """Turn an answer of the model into a name.

    Args:
        raw: The text of the model.

    Returns:
        The name in one line without quotes and with at most MAX_NAME_LENGTH characters, None if nothing usable is left.
    """
    title = " ".join(raw.split()).strip(QUOTES + " .")
    return shorten(title, sessions.MAX_NAME_LENGTH) or None


def _is_in_word(text: str, position: int) -> bool:
    """Whether a word is cut at a position. Japanese and Chinese have no spaces and can be cut anywhere."""
    return not any(char.isspace() or is_kana(char) or is_kanji(char) for char in text[position - 1 : position + 1])


def shorten(text: str, length: int = TEXT_TITLE_LENGTH) -> str:
    """Shorten a text to one line, by default for the name of a session.

    Args:
        text: The text.
        length: The maximum number of characters.

    Returns:
        The start of the text, with an ellipsis if it was too long. It ends between two words unless they are very long.
    """
    text = " ".join(text.split())
    if len(text) <= length:
        return text
    start = text[: length - 1]
    if _is_in_word(text, length - 1) and (end := start.rfind(" ")) >= length // 2:
        start = start[:end]
    return start.rstrip() + "…"


def text_title(lines: list[list[Word]]) -> str:
    """Name a session after its transcribed text: lines joined by spaces, see `shorten`.

    Args:
        lines: The lines of a render.

    Returns:
        The text, with an ellipsis if it was cut (e.g. "往人" or "日本語を勉強します 毎日練習する…").
    """
    return shorten(" ".join("".join(word["text"] for word in line) for line in lines))


def apply_title(conn: sqlite3.Connection, session_id: int, raw_title: str) -> bool:
    """Name a session that has no name.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        raw_title: The proposed name.

    Returns:
        True if the name was changed.
    """
    title = clean_title(raw_title)
    return title is not None and sessions.set_inferred_name(conn, session_id, title)


def infer_title_from_message(conn: sqlite3.Connection, assistant: Assistant, session_id: int, message: str) -> bool:
    """Infer the session name from the first chat message (only for sessions without a name yet).

    Failures are logged and ignored: the session stays without a name and the chat continues.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
        session_id: The id of the session.
        message: The first message of the user.

    Returns:
        True if the name was changed.
    """
    if not message.strip() or not sessions.needs_name(conn, session_id):
        return False
    try:
        result = assistant.ask(TITLE, [user(message)])
    except LLMError:
        logger.warning("Title inference failed for session %d, it stays without a name", session_id)
        return False
    return apply_title(conn, session_id, result.title)
