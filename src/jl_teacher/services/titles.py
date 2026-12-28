"""Session name inference. A session keeps its placeholder name until its first content arrives."""

import logging
import sqlite3

from jl_teacher.config import Settings
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.messages import system, user
from jl_teacher.llm.schemas.kanji import SessionTitle
from jl_teacher.llm.templates import render_prompt
from jl_teacher.repository import sessions
from jl_teacher.repository.renders import Word

logger = logging.getLogger(__name__)

QUOTES = "\"'`「」『』"
TEXT_TITLE_LENGTH = 30  # characters of a text used as the name of its session


def clean_title(raw: str) -> str | None:
    """Collapse whitespace, strip quotes and cut to the maximum length. None if nothing usable is left."""
    title = " ".join(raw.split()).strip(QUOTES + " .")
    return title[: sessions.MAX_NAME_LENGTH].strip() or None


def shorten(text: str) -> str:
    """The start of a text as a session name: whitespace collapsed, cut to TEXT_TITLE_LENGTH with an ellipsis."""
    text = " ".join(text.split())
    return text if len(text) <= TEXT_TITLE_LENGTH else text[:TEXT_TITLE_LENGTH].rstrip() + "…"


def text_title(lines: list[list[Word]]) -> str:
    """Name a session after its transcribed text: lines joined by spaces, cut to TEXT_TITLE_LENGTH characters.

    Args:
        lines: The lines of a render.

    Returns:
        The text, with an ellipsis if it was cut (e.g. "往人" or "日本語を勉強します 毎日練習する…").
    """
    return shorten(" ".join("".join(word["text"] for word in line) for line in lines))


def apply_title(conn: sqlite3.Connection, session_id: int, raw_title: str) -> bool:
    """Use `raw_title` as the session name if the session still has its placeholder name. True if changed."""
    title = clean_title(raw_title)
    return title is not None and sessions.set_inferred_name(conn, session_id, title)


def infer_title_from_message(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, session_id: int, message: str
) -> bool:
    """Infer the session name from the first chat message (only for sessions without a name yet).

    Failures are logged and ignored: the session keeps its placeholder name and the chat continues.

    Returns:
        True if the name was changed.
    """
    if not message.strip() or not sessions.needs_name(conn, session_id):
        return False
    messages = [system(render_prompt("kanji/title")), user(message)]
    try:
        result = llm.parse(settings.models["chat"].model, messages, SessionTitle, None)
    except LLMError:
        logger.warning("Title inference failed for session %d, keeping placeholder name", session_id)
        return False
    return apply_title(conn, session_id, result.title)
