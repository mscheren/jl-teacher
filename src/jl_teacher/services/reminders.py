"""Creates the learning focus and selects the alerts according to the schedule."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from jl_teacher.catalogue import Catalogue, catalogue
from jl_teacher.llm.assistant import Assistant
from jl_teacher.repository import reminders as state
from jl_teacher.repository.focus import FocusReport, latest_report
from jl_teacher.services.focus_answer import MAX_NOTIFICATION_LENGTH
from jl_teacher.services.focus_state import open_report
from jl_teacher.services.learning import CREATION_LOCK, create_focus
from jl_teacher.services.photo_reading import read_before_focus
from jl_teacher.services.schedule import Event, Schedule


@dataclass(frozen=True)
class Outcome:
    """What a run did."""

    summary: FocusReport | None = None  # the result of `create_focus`
    alert: FocusReport | None = None  # to be shown as a notification


def _alert(conn: sqlite3.Connection, schedule: Schedule, now: datetime, texts: Catalogue) -> FocusReport | None:
    """The report with its open points. With `skip_unchanged` only if it was created since the last summary."""
    report = latest_report(conn)
    if report and schedule.settings.skip_unchanged:
        summary_time = schedule.last_summary(now)
        if not summary_time or datetime.fromisoformat(f"{report['created_at']}+00:00") < summary_time:
            return None
    return open_report(conn, report, texts, MAX_NOTIFICATION_LENGTH) if report else None


def run_due(
    conn: sqlite3.Connection,
    assistant: Assistant,
    schedule: Schedule,
    now: datetime,
    prepare: Callable[[], object] = lambda: None,
) -> Outcome:
    """Handle the events of today since the last run once, several alerts as one. Commits.

    If the process ends during the request, a later call repeats it. Nothing happens while another process does it.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
        schedule: The times of the events.
        now: The current time with a time zone.
        prepare: Called before a summary is created.

    Returns:
        What was done.
    """
    after = state.checked_until(conn, now)
    kinds = {event.kind for event in schedule.due(after, now)}
    is_claimed = bool(kinds) and state.claim(conn, after, now)
    conn.commit()
    if not is_claimed:
        return Outcome()
    try:
        summary = None
        if "summary" in kinds:
            prepare()
            read_before_focus(conn, assistant)
            with CREATION_LOCK:
                summary = create_focus(conn, assistant)
                conn.commit()
        texts = catalogue(assistant.settings.language)
        return Outcome(summary, _alert(conn, schedule, now, texts) if "alert" in kinds else None)
    finally:
        conn.rollback()
        state.finish(conn, now)
        conn.commit()


def planned_events(conn: sqlite3.Connection, schedule: Schedule, now: datetime) -> list[Event]:
    """The next events up to the first alert, which can be handled without a network. Commits.

    Args:
        conn: The database connection.
        schedule: The times of the events.
        now: The current time with a time zone.

    Returns:
        The events in the order of their time. Missed ones are in the past.
    """
    events = schedule.due(state.checked_until(conn, now), now)
    conn.commit()
    for event in schedule.upcoming(now):
        if events and events[-1].kind == "alert":
            break
        events.append(event)
    return events
