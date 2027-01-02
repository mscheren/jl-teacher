"""What the learner said about the points of a learning focus."""

import json
import sqlite3
from collections.abc import Collection
from typing import Literal, cast

from jl_teacher.repository.focus import FocusPoint
from jl_teacher.repository.sessions import Kind, create_session, touch_session

# "open" is stored if the learner takes an assessment back, because other devices know the session already
State = Literal["open", "known", "dismissed", "wrong"]


def point_states(conn: sqlite3.Connection, uids: Collection[str]) -> dict[str, State]:
    """The states of points.

    Args:
        conn: The database connection.
        uids: The uids of the points.

    Returns:
        The states by uid. Points that the learner did not assess are missing.
    """
    rows = conn.execute(
        "SELECT s.uid, p.state FROM points AS p JOIN sessions AS s ON s.id = p.session_id "
        "WHERE s.uid IN (SELECT value FROM json_each(?))",
        (json.dumps(sorted(uids)),),
    )
    return {row["uid"]: cast(State, row["state"]) for row in rows}


def set_state(conn: sqlite3.Connection, uid: str, point: FocusPoint, state: State) -> None:
    """Store the state of a point in a session with its uid. The caller commits.

    Args:
        conn: The database connection.
        uid: The uid of the point.
        point: Its content.
        state: The new state.
    """
    row = conn.execute("SELECT id FROM sessions WHERE uid = ? AND kind = ?", (uid, Kind.POINT)).fetchone()
    if row:
        conn.execute("UPDATE points SET state = ? WHERE session_id = ?", (state, row["id"]))
        touch_session(conn, row["id"])
        return
    conn.execute(
        "INSERT INTO points (session_id, topic, example, state) VALUES (?, ?, ?, ?)",
        (create_session(conn, Kind.POINT, uid), point["topic"], point["example"], state),
    )
