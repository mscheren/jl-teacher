"""Session API for all functions: list, create, read, rename, delete."""

from typing import Any

from flask import Blueprint, Response, jsonify, request

from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind
from jl_teacher.web.common import db, json_error, require_session
from jl_teacher.web.payloads import session_payload

bp = Blueprint("sessions", __name__, url_prefix="/api/sessions")

UNKNOWN_KIND = f"The kind must be one of: {', '.join(Kind)}."


def _kind(value: Any) -> Kind | None:
    return Kind(value) if value in list(Kind) else None


def _body() -> dict[str, Any]:
    body: Any = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


@bp.get("")
def list_sessions() -> Response | tuple[Response, int]:
    """Sessions of one function for the sidebar. Query parameter: `kind`."""
    kind = _kind(request.args.get("kind"))
    if kind is None:
        return json_error(400, UNKNOWN_KIND)
    return jsonify({"sessions": session_repo.list_sessions(db(), kind)})


@bp.post("")
def create_session() -> tuple[Response, int]:
    """Create a session with a placeholder name; the name is inferred from its first content. Body: `{"kind": str}`."""
    kind = _kind(_body().get("kind"))
    if kind is None:
        return json_error(400, UNKNOWN_KIND)
    conn = db()
    session_id = session_repo.create_session(conn, kind)
    conn.commit()
    return jsonify(session_payload(session_id)), 201


@bp.get("/<int:session_id>")
def get_session(session_id: int) -> Response:
    """Session with its content and messages."""
    return jsonify(session_payload(session_id))


@bp.patch("/<int:session_id>")
def rename_session(session_id: int) -> Response | tuple[Response, int]:
    """Rename a session. Body: `{"name": str}`."""
    require_session(session_id)
    name = _body().get("name")
    if not isinstance(name, str) or not " ".join(name.split()):
        return json_error(400, "The name must not be empty.")
    name = " ".join(name.split())
    if len(name) > session_repo.MAX_NAME_LENGTH:
        return json_error(400, f"The name must not be longer than {session_repo.MAX_NAME_LENGTH} characters.")
    conn = db()
    session_repo.rename_session(conn, session_id, name)
    conn.commit()
    return jsonify({"session": session_repo.get_session(conn, session_id)})


@bp.delete("/<int:session_id>")
def delete_session(session_id: int) -> tuple[str, int]:
    """Delete a session with all its data."""
    require_session(session_id)
    conn = db()
    session_repo.delete_session(conn, session_id)
    conn.commit()
    return "", 204
