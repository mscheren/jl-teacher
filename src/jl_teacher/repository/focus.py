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
    offered: dict[str, int]  # impressions in the request: session id and revision


class FocusReport(NewReport):
    """A stored report, the time is in UTC."""

    id: int
    created_at: str


class ReportEntry(TypedDict):
    """A report without its content."""

    id: int
    created_at: str
    title: str


class Offer(TypedDict):
    """A report whose request contained an impression."""

    report: int
    is_used: bool  # a point refers to it
    is_missed: bool  # no point refers to any of the impressions in the request


def _report(row: sqlite3.Row | None) -> FocusReport | None:
    if row is None:
        return None
    return cast(FocusReport, {**dict(row), "result": json.loads(row["result"]), "offered": json.loads(row["offered"])})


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
        "INSERT OR REPLACE INTO focus_reports (id, since, title, notification, result, source, facts_hash, offered) "
        "VALUES (:id, :since, :title, :notification, :result, :source, :facts_hash, :offered)",
        {
            **report,
            "id": report_id,
            "result": json.dumps(report["result"], ensure_ascii=False),
            "offered": json.dumps(report["offered"]),
        },
    )
    if cursor.lastrowid is None:
        raise RuntimeError("INSERT into focus_reports returned no id")
    return cursor.lastrowid


def offers(conn: sqlite3.Connection, session_id: int, revision: int) -> list[Offer]:
    """The reports of the model whose request contained this revision of an impression, newest first."""
    rows = conn.execute(
        "SELECT id, EXISTS (SELECT 1 FROM json_each(result, '$.points') AS p, json_each(p.value, '$.sessions') AS s "
        "WHERE s.value = :session) AS is_used, "
        "NOT EXISTS (SELECT 1 FROM json_each(result, '$.points') AS p, json_each(p.value, '$.sessions') AS s, "
        "json_each(offered) AS o WHERE o.key = CAST(s.value AS TEXT)) AS is_missed FROM focus_reports "
        "WHERE source = 'model' AND json_extract(offered, '$.\"' || :session || '\"') = :revision ORDER BY id DESC",
        {"session": session_id, "revision": revision},
    )
    return [{"report": row["id"], "is_used": bool(row["is_used"]), "is_missed": bool(row["is_missed"])} for row in rows]
