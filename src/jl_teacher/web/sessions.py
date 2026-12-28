"""Session API: list and create sessions of the functions, read, rename and delete all sessions."""

from typing import Any

from flask import Blueprint, Response, jsonify, request

from jl_teacher.catalogue import Text
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import FUNCTIONS, Kind
from jl_teacher.web.common import db
from jl_teacher.web.payloads import named, session_payload
from jl_teacher.web.responses import json_body, json_error, require_session

bp = Blueprint("sessions", __name__, url_prefix="/api/sessions")

UNKNOWN_KIND = Text("session.unknown_kind", kinds=", ".join(FUNCTIONS))


def _kind(value: Any) -> Kind | None:
    return Kind(value) if value in FUNCTIONS else None


@bp.get("")
def list_sessions() -> Response | tuple[Response, int]:
    """Sessions of one function for the sidebar. Query parameter: `kind`.

    Returns:
        `{"sessions": [Session]}`, the most recently changed one first, or status 400 for an unknown function.
    """
    kind = _kind(request.args.get("kind"))
    if kind is None:
        return json_error(400, UNKNOWN_KIND)
    return jsonify({"sessions": [named(session) for session in session_repo.list_sessions(db(), kind)]})


@bp.post("")
def create_session() -> tuple[Response, int]:
    """Create a session without a name, which is inferred from its first content. Body: `{"kind": str}`.

    Returns:
        The session as SessionPayload with status 201, or status 400 for an unknown function.
    """
    kind = _kind(json_body().get("kind"))
    if kind is None:
        return json_error(400, UNKNOWN_KIND)
    conn = db()
    session_id = session_repo.create_session(conn, kind)
    conn.commit()
    return jsonify(session_payload(session_id)), 201


@bp.get("/<int:session_id>")
def get_session(session_id: int) -> Response:
    """Session with its content and messages.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload.
    """
    return jsonify(session_payload(session_id))


@bp.patch("/<int:session_id>")
def rename_session(session_id: int) -> Response | tuple[Response, int]:
    """Rename a session. Body: `{"name": str}`.

    Args:
        session_id: The id of the session.

    Returns:
        `{"session": Session}`, or status 400 for an invalid name.
    """
    require_session(session_id)
    name = json_body().get("name")
    if not isinstance(name, str) or not " ".join(name.split()):
        return json_error(400, Text("session.no_name"))
    name = " ".join(name.split())
    if len(name) > session_repo.MAX_NAME_LENGTH:
        return json_error(400, Text("session.long_name", limit=session_repo.MAX_NAME_LENGTH))
    conn = db()
    session_repo.rename_session(conn, session_id, name)
    conn.commit()
    return jsonify({"session": session_repo.get_session(conn, session_id)})


@bp.delete("/<int:session_id>")
def delete_session(session_id: int) -> tuple[str, int]:
    """Delete a session with all its data.

    Args:
        session_id: The id of the session.

    Returns:
        Status 204.
    """
    require_session(session_id)
    conn = db()
    session_repo.delete_session(conn, session_id)
    conn.commit()
    return "", 204
