"""Creates the learning focus according to the schedule."""

import sqlite3
from datetime import datetime, tzinfo

from jl_teacher.config import Settings
from jl_teacher.llm.client import LLMClient
from jl_teacher.repository import reminders as state
from jl_teacher.repository.focus import FocusReport
from jl_teacher.services.learning import CREATION_LOCK, create_focus
from jl_teacher.services.schedule import due_events


def run_summary(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, now: datetime, zone: tzinfo | None = None
) -> FocusReport | None:
    """Create the learning focus once if its time has passed today since the last check. Commits.

    If the process ends during the request, a later call repeats it.

    Args:
        conn: The database.
        llm: The client for the request.
        settings: The settings with the schedule.
        now: The current time with a time zone.
        zone: The local time zone. None: the one of the computer.

    Returns:
        The report as from `create_focus`. None if nothing is due or another process creates it.
    """
    after = state.checked_until(conn, now)
    events = due_events(settings.reminders, after, now, has_alerts=settings.has_alerts, zone=zone)
    is_claimed = any(event.kind == "summary" for event in events) and state.claim(conn, after, now)
    conn.commit()
    if not is_claimed:
        return None
    try:
        with CREATION_LOCK:
            report = create_focus(conn, llm, settings)
            conn.commit()
        return report
    finally:
        conn.rollback()
        state.finish(conn, now)
        conn.commit()
