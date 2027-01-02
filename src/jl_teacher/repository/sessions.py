"""Sessions of all functions (see Kind): create, list, rename, delete."""

import sqlite3
from enum import StrEnum
from typing import Literal, TypedDict, cast
from uuid import uuid4

MAX_NAME_LENGTH = 80


class Kind(StrEnum):
    """The function of the app a session belongs to (stored in sessions.kind)."""

    KANJI = "kanji"
    CORRECTION = "correction"
    CONVERSATION = "conversation"
    DICTIONARY = "dictionary"
    IMPRESSION = "impression"  # part of the learning focus, not a function of its own
    POINT = "point"  # an assessed point of the learning focus


FUNCTIONS = tuple(kind for kind in Kind if kind not in (Kind.IMPRESSION, Kind.POINT))


class Session(TypedDict):
    """A session as stored, the timestamps are in UTC."""

    id: int
    kind: str  # see Kind
    name: str  # empty if name_source is "default"
    name_source: Literal["default", "inferred", "user"]
    created_at: str
    updated_at: str
    uid: str  # the same on all devices


def list_sessions(conn: sqlite3.Connection, kind: Kind) -> list[Session]:
    """All sessions of a function, most recently changed first.

    Args:
        conn: The database connection.
        kind: The function.

    Returns:
        The sessions, also those without a name.
    """
    rows = conn.execute("SELECT * FROM sessions WHERE kind = ? ORDER BY updated_at DESC, id DESC", (kind,))
    return [cast(Session, dict(row)) for row in rows]


def get_session(conn: sqlite3.Connection, session_id: int) -> Session | None:
    """One session.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        The session, None if it does not exist.
    """
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return cast(Session, dict(row)) if row else None


def new_session_id(conn: sqlite3.Connection) -> int:
    """An id that no session has had before.

    Args:
        conn: The database connection.

    Returns:
        The id. It is not used again, even if the session is deleted.

    Raises:
        RuntimeError: If the database returns no id.
    """
    session_id = conn.execute(
        "INSERT INTO session_ids SELECT 1 + max("
        "coalesce((SELECT max(id) FROM session_ids), 0), coalesce((SELECT max(id) FROM sessions), 0))"
    ).lastrowid
    if session_id is None:
        raise RuntimeError("INSERT into session_ids returned no id")
    return session_id


def create_session(conn: sqlite3.Connection, kind: Kind, uid: str | None = None) -> int:
    """Create a session without a name.

    Args:
        conn: The database connection.
        kind: The function.
        uid: The uid, None for a new one.

    Returns:
        The id of the session.
    """
    session_id = new_session_id(conn)
    conn.execute(
        "INSERT INTO sessions (id, kind, name, uid) VALUES (?, ?, '', ?)", (session_id, kind, uid or uuid4().hex)
    )
    return session_id


def rename_session(conn: sqlite3.Connection, session_id: int, name: str) -> bool:
    """Set a name of the user, which an inferred name never replaces.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        name: The name.

    Returns:
        False if the session does not exist.
    """
    cursor = conn.execute(
        "UPDATE sessions SET name = ?, name_source = 'user', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (name, session_id),
    )
    return cursor.rowcount > 0


def set_inferred_name(conn: sqlite3.Connection, session_id: int, name: str, is_replacing: bool = False) -> bool:
    """Set an inferred name, which never replaces one of the user.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        name: The name.
        is_replacing: Also replace an earlier inferred name.

    Returns:
        True if the name was changed.
    """
    cursor = conn.execute(
        "UPDATE sessions SET name = ?, name_source = 'inferred' "
        "WHERE id = ? AND (name_source = 'default' OR (? AND name_source = 'inferred'))",
        (name, session_id, is_replacing),
    )
    return cursor.rowcount > 0


def needs_name(conn: sqlite3.Connection, session_id: int) -> bool:
    """Whether a session still has no name.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        False if it has a name or does not exist.
    """
    row = conn.execute("SELECT name_source FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return row is not None and row["name_source"] == "default"


def touch_session(conn: sqlite3.Connection, session_id: int) -> None:
    """Mark a session as changed, which moves it to the top of the list.

    Args:
        conn: The database connection.
        session_id: The id of the session.
    """
    conn.execute("UPDATE sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (session_id,))


def delete_session(conn: sqlite3.Connection, session_id: int) -> bool:
    """Delete a session with all its data.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        False if it did not exist.
    """
    return conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,)).rowcount > 0
