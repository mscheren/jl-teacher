"""Learning focus API: the reports and the creation of a new one."""

from typing import Literal, TypedDict

from flask import Blueprint, Response, jsonify

from jl_teacher.catalogue import Text
from jl_teacher.repository import focus as focus_repo
from jl_teacher.repository.focus import FocusReport, ReportEntry
from jl_teacher.repository.sessions import get_session
from jl_teacher.services.learning import CREATION_LOCK, create_focus
from jl_teacher.services.photo_reading import read_before_focus
from jl_teacher.web.cancellation import CANCELLED, keep_result
from jl_teacher.web.common import assistant, db, settings
from jl_teacher.web.payloads import named
from jl_teacher.web.responses import json_error, reject
from jl_teacher.web.storage import synchronizer

bp = Blueprint("focus", __name__, url_prefix="/api/focus")


class Source(TypedDict):
    """A session that a point refers to. Kind and name are None if it was deleted."""

    id: int
    kind: str | None
    name: str | None


class FocusPayload(TypedDict):
    """The history and the report to show, None if there is none."""

    reports: list[ReportEntry]
    report: FocusReport | None
    sources: list[Source]
    days: int  # the period of a new report


class CreatedPayload(FocusPayload):
    """The answer to a request for a new report."""

    status: Literal["new", "unchanged", "no_sessions"]


def _source(session_id: int) -> Source:
    session = get_session(db(), session_id)
    if session is None:
        return {"id": session_id, "kind": None, "name": None}
    return {"id": session_id, "kind": session["kind"], "name": named(session)["name"]}


def _payload(report: FocusReport | None) -> FocusPayload:
    points = report["result"]["points"] if report else []
    ids = sorted({session_id for point in points for session_id in point["sessions"]})
    return {
        "reports": focus_repo.list_reports(db()),
        "report": report,
        "sources": [_source(session_id) for session_id in ids],
        "days": settings().focus.days,
    }


@bp.get("")
def get_latest() -> Response:
    """The latest report with the history.

    Returns:
        A FocusPayload.
    """
    return jsonify(_payload(focus_repo.latest_report(db())))


@bp.get("/latest")
def get_latest_entry() -> Response:
    """The latest report for the hint in the app.

    Returns:
        `{"report": ReportEntry | null}`.
    """
    return jsonify({"report": focus_repo.latest_entry(db())})


@bp.get("/<int:report_id>")
def get_report(report_id: int) -> Response:
    """One report with the history.

    Args:
        report_id: The id of the report.

    Returns:
        A FocusPayload, or status 404.
    """
    report = focus_repo.get_report(db(), report_id)
    if report is None:
        reject(404, Text("focus.not_found"))
    return jsonify(_payload(report))


@bp.post("")
def post_report() -> Response | tuple[Response, int]:
    """Create a report about the recent sessions.

    Returns:
        The latest report as CreatedPayload. If the request was cancelled, status 409 and nothing is stored.
    """
    conn = db()
    last = focus_repo.latest_report(conn)
    synchronizer().run_and_wait()
    read_before_focus(conn, assistant())
    with CREATION_LOCK:
        report = create_focus(conn, assistant())
        if not keep_result():
            return json_error(409, CANCELLED)
        conn.commit()
    status: Literal["new", "unchanged", "no_sessions"] = "unchanged" if report == last else "new"
    payload: CreatedPayload = {**_payload(report or last), "status": status if report else "no_sessions"}
    return jsonify(payload)
