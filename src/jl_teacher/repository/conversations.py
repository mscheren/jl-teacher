"""The situation of a conversation: scenario and roles."""

import sqlite3
from typing import Any


def get_situation(conn: sqlite3.Connection, session_id: int) -> dict[str, Any] | None:
    """The situation as `{"scenario", "learner_role", "partner_role"}`, or None before the first understood message."""
    row = conn.execute(
        "SELECT scenario, learner_role, partner_role FROM conversations WHERE session_id = ?", (session_id,)
    ).fetchone()
    return dict(row) if row else None


def set_situation(
    conn: sqlite3.Connection, session_id: int, scenario: str, learner_role: str, partner_role: str
) -> None:
    """Create or replace the situation of the session."""
    conn.execute(
        "INSERT INTO conversations (session_id, scenario, learner_role, partner_role) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (session_id) DO UPDATE SET scenario = excluded.scenario, learner_role = excluded.learner_role, "
        "partner_role = excluded.partner_role",
        (session_id, scenario, learner_role, partner_role),
    )
