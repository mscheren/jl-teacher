"""The learning summary of a conversation. A conversation with a summary is closed."""

import json
import sqlite3
from typing import Literal, NotRequired, TypedDict, cast


class SummaryCorrection(TypedDict):
    """A phrase of the learner that is wrong or unnatural."""

    category: Literal["word", "grammar", "unnatural"]
    quote: str
    better: str
    explanation: str


class SummaryExpression(TypedDict):
    """A phrase that the learner could have used in this situation."""

    phrase: str
    usage: str
    translation: NotRequired[str]


class SummaryResult(TypedDict):
    """What the UI shows for a closed conversation."""

    overview: str
    corrections: list[SummaryCorrection]
    expressions: list[SummaryExpression]
    is_partial: bool  # the start of the conversation was too long for the request
    is_flawless: NotRequired[bool]  # the model found no errors, also none that it could not explain


def add_summary(conn: sqlite3.Connection, session_id: int, result: SummaryResult, last_message: int) -> bool:
    """Store the summary, which closes the conversation.

    Args:
        conn: The caller commits.
        session_id: The conversation.
        result: The summary.
        last_message: The id of the newest message that the summary is about.

    Returns:
        False if the conversation has another newest message by now, or already a summary.
    """
    cursor = conn.execute(
        "INSERT INTO conversation_summaries (session_id, result) SELECT ?, ? "
        "WHERE (SELECT max(id) FROM messages WHERE session_id = ?) = ? ON CONFLICT (session_id) DO NOTHING",
        (session_id, json.dumps(result, ensure_ascii=False), session_id, last_message),
    )
    return cursor.rowcount > 0


def get_summary(conn: sqlite3.Connection, session_id: int) -> SummaryResult | None:
    """The summary of a conversation.

    Args:
        conn: The database.
        session_id: The conversation.

    Returns:
        The summary, None if the conversation is open.
    """
    row = conn.execute("SELECT result FROM conversation_summaries WHERE session_id = ?", (session_id,)).fetchone()
    return cast(SummaryResult, json.loads(row["result"])) if row else None


def delete_summary(conn: sqlite3.Connection, session_id: int) -> bool:
    """Delete the summary, which opens the conversation again.

    Args:
        conn: The caller commits.
        session_id: The conversation.

    Returns:
        False if the conversation was open.
    """
    return conn.execute("DELETE FROM conversation_summaries WHERE session_id = ?", (session_id,)).rowcount > 0
