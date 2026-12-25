"""The single corrected text per correction session."""

import json
import sqlite3
from typing import Any


def add_correction(conn: sqlite3.Connection, session_id: int, text: str, result: dict[str, Any]) -> bool:
    """Store the text and its correction. Returns False if the session already has one."""
    cursor = conn.execute(
        "INSERT INTO corrections (session_id, text, result) VALUES (?, ?, ?) ON CONFLICT (session_id) DO NOTHING",
        (session_id, text, json.dumps(result, ensure_ascii=False)),
    )
    return cursor.rowcount > 0


def get_correction(conn: sqlite3.Connection, session_id: int) -> dict[str, Any] | None:
    """The correction of the session as `{"text": str, "result": dict}`, or None."""
    row = conn.execute("SELECT text, result FROM corrections WHERE session_id = ?", (session_id,)).fetchone()
    return {"text": row["text"], "result": json.loads(row["result"])} if row else None
