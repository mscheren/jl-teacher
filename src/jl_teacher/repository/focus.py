"""Stored reports with the learning focus."""

import json
import sqlite3
from typing import Literal, TypedDict, cast


class FocusPoint(TypedDict):
    """One thing to practise. Without the model, the exercise is empty."""

    topic: str
    reason: str
    example: str
    exercise: str
    sessions: list[int]  # the source, some may have been deleted since


class FocusResult(TypedDict):
    """The content of a report."""

    points: list[FocusPoint]
    problem: str  # why the model gave no answer, empty if it did


class NewReport(TypedDict):
    """A report before it is stored."""

    since: str  # start of the period in UTC
    title: str
    notification: str
    result: FocusResult
    source: Literal["model", "local"]
    facts_hash: str


class FocusReport(NewReport):
    """A stored report, the time is in UTC."""

    id: int
    created_at: str


class ReportEntry(TypedDict):
    """A report without its content."""

    id: int
    created_at: str
    title: str


def _report(row: sqlite3.Row | None) -> FocusReport | None:
    if row is None:
        return None
    return cast(FocusReport, {**dict(row), "result": json.loads(row["result"])})


def get_report(conn: sqlite3.Connection, report_id: int) -> FocusReport | None:
    """One report, or None if it does not exist."""
    return _report(conn.execute("SELECT * FROM focus_reports WHERE id = ?", (report_id,)).fetchone())


def list_reports(conn: sqlite3.Connection) -> list[ReportEntry]:
    """All reports, newest first."""
    rows = conn.execute("SELECT id, created_at, title FROM focus_reports ORDER BY id DESC")
    return [cast(ReportEntry, dict(row)) for row in rows]


def latest_report(conn: sqlite3.Connection) -> FocusReport | None:
    """The newest report, or None if there is none."""
    return _report(conn.execute("SELECT * FROM focus_reports ORDER BY id DESC LIMIT 1").fetchone())


def latest_entry(conn: sqlite3.Connection) -> ReportEntry | None:
    """The newest report without its content, or None if there is none."""
    row = conn.execute("SELECT id, created_at, title FROM focus_reports ORDER BY id DESC LIMIT 1").fetchone()
    return cast(ReportEntry, dict(row)) if row else None


def save_report(conn: sqlite3.Connection, report: NewReport, report_id: int | None = None) -> int:
    """Store a report and return its id. With `report_id` it replaces this one."""
    cursor = conn.execute(
        "INSERT OR REPLACE INTO focus_reports (id, since, title, notification, result, source, facts_hash) "
        "VALUES (:id, :since, :title, :notification, :result, :source, :facts_hash)",
        {**report, "id": report_id, "result": json.dumps(report["result"], ensure_ascii=False)},
    )
    if cursor.lastrowid is None:
        raise RuntimeError("INSERT into focus_reports returned no id")
    return cursor.lastrowid
