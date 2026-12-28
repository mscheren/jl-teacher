"""API for what prevents the notifications of the learning focus on this device."""

from flask import Blueprint, Response, abort, jsonify

from jl_teacher.alerts import PROBLEMS
from jl_teacher.web.common import alerts

bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")


@bp.get("")
def get_problems() -> Response:
    """What prevents the alerts.

    Returns:
        `{"problems": [Problem]}`, empty if the reminders are off or the platform shows no notifications.
    """
    service = alerts()
    return jsonify({"problems": service.problems() if service else []})


@bp.post("/<problem>")
def open_settings(problem: str) -> tuple[str, int]:
    """Open the page of the system settings for a problem.

    Args:
        problem: One of PROBLEMS.

    Returns:
        Status 204, or 404 for an unknown problem or without notifications.
    """
    service = alerts()
    if service is None or problem not in PROBLEMS:
        abort(404)
    service.open(problem)
    return "", 204
