"""Points of the learning focus that the learner has closed."""

import sqlite3
from uuid import uuid4

from jl_teacher.catalogue import Catalogue, Text
from jl_teacher.repository.focus import FocusPoint, FocusReport
from jl_teacher.repository.learning import has_only_rejected
from jl_teacher.repository.points import State, point_states
from jl_teacher.services.titles import shorten


def _key(point: FocusPoint) -> tuple[str, str]:
    return point["topic"], point["example"]


def with_uids(points: list[FocusPoint], replaced: FocusReport | None = None) -> list[FocusPoint]:
    """Make the points of a new report distinguishable on all devices.

    Args:
        points: The points.
        replaced: The report that the new one replaces. Its equal points stay the same ones, so they stay closed.

    Returns:
        New points.
    """
    known = {
        _key(point): point["uid"] for point in (replaced["result"]["points"] if replaced else []) if "uid" in point
    }
    return [{**point, "uid": known.pop(_key(point), "") or uuid4().hex} for point in points]


def states_of(conn: sqlite3.Connection, report: FocusReport) -> dict[str, State]:
    """The states of the points of a report.

    Args:
        conn: The database connection.
        report: The report.

    Returns:
        The states by uid of the point. Points that the learner did not assess are missing, unless the learner rejected
        all corrections that they are about. These are wrong.
    """
    points = {point["uid"]: point["sessions"] for point in report["result"]["points"] if "uid" in point}
    wrong: dict[str, State] = {
        uid: "wrong" for uid, ids in points.items() if ids and all(has_only_rejected(conn, number) for number in ids)
    }
    return wrong | point_states(conn, points)


def open_points(conn: sqlite3.Connection, report: FocusReport) -> list[FocusPoint]:
    """The points that the learner has not closed.

    Args:
        conn: The database connection.
        report: The report.

    Returns:
        The points in the order of the report.
    """
    states = states_of(conn, report)
    return [point for point in report["result"]["points"] if states.get(point.get("uid", ""), "open") == "open"]


def open_report(conn: sqlite3.Connection, report: FocusReport, texts: Catalogue, max_length: int) -> FocusReport | None:
    """A report with title and notification for the points that are still open.

    Args:
        conn: The database connection.
        report: The report.
        texts: The texts of the interface.
        max_length: The most characters of the notification.

    Returns:
        The unchanged report if no point is closed, None if all are.
    """
    points = open_points(conn, report)
    if len(points) == len(report["result"]["points"]):
        return report
    if not points:
        return None
    topics = ", ".join(point["topic"] for point in points)
    notification = shorten(texts.render(Text("focus.review", topics=topics)), max_length)
    return {**report, "title": shorten(topics), "notification": notification}
