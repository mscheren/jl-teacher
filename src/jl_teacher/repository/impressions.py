"""Impressions: what the learner came across during the day, as a photo, text or spoken sentence."""

import sqlite3
from typing import Literal, TypedDict, cast

from jl_teacher.repository.sessions import Kind

Source = Literal["photo", "text", "voice"]


class Impression(TypedDict):
    """The content of an impression session. The photo is its render."""

    source: Source
    text: str  # empty for a photo that was not read yet or contains no text
    note: str  # about the situation, can be empty
    revision: int  # increased when the learning focus should use the impression again


def add_impression(conn: sqlite3.Connection, session_id: int, source: Source, text: str, note: str) -> None:
    """Store the content of a new session."""
    conn.execute(
        "INSERT INTO impressions (session_id, source, text, note) VALUES (?, ?, ?, ?)", (session_id, source, text, note)
    )


def get_impression(conn: sqlite3.Connection, session_id: int) -> Impression | None:
    """The impression of the session, or None."""
    row = conn.execute(
        "SELECT source, text, note, revision FROM impressions WHERE session_id = ?", (session_id,)
    ).fetchone()
    return cast(Impression, dict(row)) if row else None


def list_impressions(conn: sqlite3.Connection) -> list[int]:
    """The sessions of all impressions, newest first."""
    rows = conn.execute("SELECT id FROM sessions WHERE kind = ? ORDER BY created_at DESC, id DESC", (Kind.IMPRESSION,))
    return [row["id"] for row in rows]


def change_impression(conn: sqlite3.Connection, session_id: int, text: str, note: str) -> None:
    """Replace text and note, and offer the impression to the learning focus again."""
    conn.execute(
        "UPDATE impressions SET text = ?, note = ?, revision = revision + 1 WHERE session_id = ?",
        (text, note, session_id),
    )


def is_unread(conn: sqlite3.Connection, session_id: int) -> bool:
    """True for a photo that was not read yet."""
    row = conn.execute(
        "SELECT json_extract(result, '$.status') AS status FROM renders WHERE session_id = ?", (session_id,)
    ).fetchone()
    return row is not None and row["status"] == "unread"
