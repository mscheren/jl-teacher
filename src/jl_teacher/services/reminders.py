"""Creates the learning focus and selects the alerts according to the schedule."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from jl_teacher.config import Settings
from jl_teacher.llm.client import LLMClient
from jl_teacher.repository import reminders as state
from jl_teacher.repository.focus import FocusReport, latest_report
from jl_teacher.services.learning import CREATION_LOCK, create_focus
from jl_teacher.services.photo_reading import read_before_focus
from jl_teacher.services.schedule import Event, Schedule


@dataclass(frozen=True)
class Outcome:
    """What a run did."""

    summary: FocusReport | None = None  # the result of `create_focus`
    alert: FocusReport | None = None  # to be shown as a notification


def _alert(conn: sqlite3.Connection, schedule: Schedule, now: datetime) -> FocusReport | None:
    """The report for an alert. With `skip_unchanged` only if it was created since the last time of a summary."""
    report = latest_report(conn)
    if report is None or not schedule.settings.skip_unchanged:
        return report
    summary_time = schedule.last_summary(now)
    created = datetime.fromisoformat(f"{report['created_at']}+00:00")
    return report if summary_time and created >= summary_time else None


def run_due(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    conn: sqlite3.Connection,
    llm: LLMClient,
    settings: Settings,
    schedule: Schedule,
    now: datetime,
    prepare: Callable[[], object] = lambda: None,
) -> Outcome:
    """Handle the events of today since the last run once, several alerts as one. Commits.

    If the process ends during the request, a later call repeats it. Nothing happens while another process does it.
    `prepare` is called before a summary is created.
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
            read_before_focus(conn, llm, settings)
            with CREATION_LOCK:
                summary = create_focus(conn, llm, settings)
                conn.commit()
        return Outcome(summary, _alert(conn, schedule, now) if "alert" in kinds else None)
    finally:
        conn.rollback()
        state.finish(conn, now)
        conn.commit()


def planned_events(conn: sqlite3.Connection, schedule: Schedule, now: datetime) -> list[Event]:
    """The next events up to the first alert, which can be handled without a network. Missed ones are in the past."""
    events = schedule.due(state.checked_until(conn, now), now)
    conn.commit()
    for event in schedule.upcoming(now):
        if events and events[-1].kind == "alert":
            break
        events.append(event)
    return events
