"""Impressions: what the learner came across during the day, as a photo, text or spoken sentence."""

import json
import sqlite3
from typing import Literal, TypedDict, cast

from jl_teacher.repository.renders import ReadPhoto
from jl_teacher.repository.sessions import Kind

Source = Literal["photo", "text", "voice"]


class Impression(TypedDict):
    """The content of an impression session. The photo is its render."""

    source: Source
    text: str  # empty for a photo that was not read yet or contains no text
    note: str  # about the situation, can be empty
    revision: int  # increased when the learning focus should use the impression again


def add_impression(conn: sqlite3.Connection, session_id: int, source: Source, text: str, note: str) -> None:
    """Store the content of a new session.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        source: How the impression was entered.
        text: The text, empty for a photo that was not read yet.
        note: The situation in the words of the learner.
    """
    conn.execute(
        "INSERT INTO impressions (session_id, source, text, note) VALUES (?, ?, ?, ?)", (session_id, source, text, note)
    )


def get_impression(conn: sqlite3.Connection, session_id: int) -> Impression | None:
    """The impression of a session.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        The impression, None if there is none.
    """
    row = conn.execute(
        "SELECT source, text, note, revision FROM impressions WHERE session_id = ?", (session_id,)
    ).fetchone()
    return cast(Impression, dict(row)) if row else None


def list_impressions(conn: sqlite3.Connection) -> list[int]:
    """The sessions of all impressions, newest first.

    Args:
        conn: The database connection.

    Returns:
        The ids of the sessions.
    """
    rows = conn.execute("SELECT id FROM sessions WHERE kind = ? ORDER BY created_at DESC, id DESC", (Kind.IMPRESSION,))
    return [row["id"] for row in rows]


def change_impression(conn: sqlite3.Connection, session_id: int, text: str, note: str) -> None:
    """Replace text and note, and offer the impression to the learning focus again.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        text: The new text.
        note: The new note.
    """
    conn.execute(
        "UPDATE impressions SET text = ?, note = ?, revision = revision + 1 WHERE session_id = ?",
        (text, note, session_id),
    )


def is_unread(conn: sqlite3.Connection, session_id: int) -> bool:
    """Whether a photo still has to be read.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        True for a photo that was not read yet, False if its result is damaged.
    """
    row = conn.execute(
        "SELECT CASE WHEN json_valid(result) THEN json_extract(result, '$.status') END AS status FROM renders "
        "WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return row is not None and row["status"] == "unread"


def unread_photos(conn: sqlite3.Connection, limit: int) -> list[int]:
    """The sessions of the newest photos that were not read yet.

    Args:
        conn: The database connection.
        limit: The maximum number.

    Returns:
        The ids of the sessions, newest first.
    """
    rows = conn.execute(
        "SELECT s.id FROM sessions AS s JOIN renders AS r ON r.session_id = s.id "
        "WHERE s.kind = ? AND json_extract(r.result, '$.status') = 'unread' "
        "ORDER BY s.created_at DESC, s.id DESC LIMIT ?",
        (Kind.IMPRESSION, limit),
    )
    return [row["id"] for row in rows]


def set_reading(conn: sqlite3.Connection, session_id: int, text: str, content: str) -> bool:
    """Store what was read on a photo.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        text: The Japanese text on it.
        content: What it shows.

    Returns:
        False if the photo was deleted or read in the meantime.
    """
    result: ReadPhoto = {"status": "read", "content": content}
    cursor = conn.execute(
        "UPDATE renders SET result = ? WHERE session_id = ? AND json_extract(result, '$.status') = 'unread'",
        (json.dumps(result, ensure_ascii=False), session_id),
    )
    if cursor.rowcount:
        conn.execute("UPDATE impressions SET text = ? WHERE session_id = ?", (text, session_id))
    return cursor.rowcount > 0
