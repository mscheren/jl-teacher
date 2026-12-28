"""State of the reminders. It ensures that only one process handles an event of the schedule."""

import sqlite3
from datetime import UTC, datetime, timedelta

CLAIM_PERIOD = timedelta(minutes=10)  # afterwards the process counts as ended, longer than any request to a model
CLOCK_TOLERANCE = timedelta(hours=1)  # a clock that is set back by less does not repeat anything


def _text(time: datetime) -> str:
    return time.astimezone(UTC).isoformat(timespec="microseconds")


def restart(conn: sqlite3.Connection, now: datetime) -> None:
    """Only handle events after `now`, for example because the schedule has changed.

    Args:
        conn: The database connection.
        now: The current time with a time zone.
    """
    conn.execute("INSERT OR REPLACE INTO reminder_state (id, checked_until) VALUES (1, ?)", (_text(now),))


def checked_until(conn: sqlite3.Connection, now: datetime) -> datetime:
    """The time up to which all events were handled.

    Args:
        conn: The database connection.
        now: The current time with a time zone.

    Returns:
        The stored time. If there is none, or if it is far in the future, `now` is stored and returned.
    """
    row = conn.execute("SELECT checked_until FROM reminder_state").fetchone()
    if row is None or row["checked_until"] > _text(now + CLOCK_TOLERANCE):
        restart(conn, now)
        return now
    return datetime.fromisoformat(row["checked_until"])


def claim(conn: sqlite3.Connection, after: datetime, now: datetime) -> bool:
    """Reserve the events after a time for this process.

    Args:
        conn: The database connection.
        after: The result of `checked_until`.
        now: The current time with a time zone.

    Returns:
        False if another process handles them.
    """
    cursor = conn.execute(
        "UPDATE reminder_state SET claimed_at = :now "
        "WHERE checked_until = :after AND (claimed_at IS NULL OR claimed_at NOT BETWEEN :earliest AND :latest)",
        {
            "now": _text(now),
            "after": _text(after),
            "earliest": _text(now - CLAIM_PERIOD),
            "latest": _text(now + CLOCK_TOLERANCE),
        },
    )
    return cursor.rowcount == 1


def release(conn: sqlite3.Connection) -> None:
    """Drop the claim of a process that has ended.

    Args:
        conn: The database connection.
    """
    conn.execute("UPDATE reminder_state SET claimed_at = NULL")


def finish(conn: sqlite3.Connection, now: datetime) -> None:
    """Mark the events up to `now` as handled, the time of the claim. Without effect after `restart`.

    Args:
        conn: The database connection.
        now: The time of the claim.
    """
    now_text = _text(now)
    conn.execute(
        "UPDATE reminder_state SET checked_until = ?, claimed_at = NULL WHERE claimed_at = ?", (now_text, now_text)
    )
