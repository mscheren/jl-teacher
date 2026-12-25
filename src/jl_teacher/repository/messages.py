"""Chat messages and their image attachments."""

import json
import sqlite3
from typing import Literal, TypedDict


class Message(TypedDict):
    """A chat message with the ids of its attachments in their order."""

    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: str
    image_ids: list[int]


def add_message(
    conn: sqlite3.Connection, session_id: int, role: str, content: str, image_ids: list[int] | None = None
) -> int:
    """Store a chat message with optional attachments (images of the same session) and return its id."""
    cursor = conn.execute(
        "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)", (session_id, role, content)
    )
    message_id = cursor.lastrowid
    if message_id is None:
        raise RuntimeError("INSERT into messages returned no id")
    conn.executemany(
        "INSERT INTO message_images (message_id, image_id, position) VALUES (?, ?, ?)",
        [(message_id, image_id, position) for position, image_id in enumerate(image_ids or [])],
    )
    return message_id


def _with_attachments(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[Message]:
    """The messages of the rows (id, role, content, created_at)."""
    if not rows:
        return []
    links = conn.execute(
        "SELECT message_id, image_id FROM message_images WHERE message_id IN (SELECT value FROM json_each(?)) "
        "ORDER BY message_id, position",
        (json.dumps([row["id"] for row in rows]),),
    )
    attachments: dict[int, list[int]] = {}
    for link in links:
        attachments.setdefault(link["message_id"], []).append(link["image_id"])
    return [
        {
            "id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "created_at": row["created_at"],
            "image_ids": attachments.get(row["id"], []),
        }
        for row in rows
    ]


def get_message(conn: sqlite3.Connection, session_id: int, message_id: int) -> Message | None:
    """One message of the session, or None."""
    row = conn.execute(
        "SELECT id, role, content, created_at FROM messages WHERE id = ? AND session_id = ?", (message_id, session_id)
    ).fetchone()
    return _with_attachments(conn, [row])[0] if row else None


def recent_messages(conn: sqlite3.Connection, session_id: int, limit: int) -> list[Message]:
    """The last `limit` messages as model context: oldest first, starting with a user message."""
    history = list_messages(conn, session_id, limit=limit)
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


def list_messages(conn: sqlite3.Connection, session_id: int, limit: int | None = None) -> list[Message]:
    """Messages in chronological order; with `limit` only the most recent ones."""
    query = "SELECT id, role, content, created_at FROM messages WHERE session_id = ? ORDER BY id DESC"
    params: tuple[int, ...] = (session_id,)
    if limit is not None:
        query += " LIMIT ?"
        params = (session_id, limit)
    return _with_attachments(conn, conn.execute(query, params).fetchall()[::-1])
