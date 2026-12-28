"""The situation of a conversation: scenario and roles."""

import sqlite3
from typing import TypedDict, cast


class Situation(TypedDict):
    """What a conversation is about, in Japanese."""

    scenario: str
    learner_role: str
    partner_role: str


def get_situation(conn: sqlite3.Connection, session_id: int) -> Situation | None:
    """The situation of a role play.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        The situation, None before the first understood message.
    """
    row = conn.execute(
        "SELECT scenario, learner_role, partner_role FROM conversations WHERE session_id = ?", (session_id,)
    ).fetchone()
    return cast(Situation, dict(row)) if row else None


def set_situation(
    conn: sqlite3.Connection, session_id: int, scenario: str, learner_role: str, partner_role: str
) -> None:
    """Create or replace the situation of the session.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        scenario: What happens and where.
        learner_role: Who the learner is.
        partner_role: Who the model is.
    """
    conn.execute(
        "INSERT INTO conversations (session_id, scenario, learner_role, partner_role) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (session_id) DO UPDATE SET scenario = excluded.scenario, learner_role = excluded.learner_role, "
        "partner_role = excluded.partner_role",
        (session_id, scenario, learner_role, partner_role),
    )
