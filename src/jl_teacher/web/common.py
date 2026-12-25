"""Request-scoped helpers shared by the blueprints: DB connection, settings, clients, access check, errors."""

import hmac
import logging
import sqlite3
from typing import Any, cast

from flask import Flask, Response, abort, current_app, g, jsonify, request
from werkzeug.exceptions import HTTPException

from jl_teacher.config import Settings
from jl_teacher.db import connect
from jl_teacher.dictionary.client import KanjiDictionary
from jl_teacher.llm.client import LLMClient
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind

logger = logging.getLogger(__name__)

SETTINGS_KEY = "jl_settings"
LLM_KEY = "jl_llm"
DICTIONARY_KEY = "jl_dictionary"
ACCESS_COOKIE = "jl_token"


def settings() -> Settings:
    """The app's settings."""
    return cast(Settings, current_app.extensions[SETTINGS_KEY])


def llm() -> LLMClient:
    """The app's LLM client."""
    return cast(LLMClient, current_app.extensions[LLM_KEY])


def dictionary() -> KanjiDictionary:
    """The app's Kanji dictionary client."""
    return cast(KanjiDictionary, current_app.extensions[DICTIONARY_KEY])


def db() -> sqlite3.Connection:
    """The connection for the current request (opened on first use)."""
    if "db" not in g:
        g.db = connect(settings().db_path)
    return cast(sqlite3.Connection, g.db)


def close_db(_exc: BaseException | None = None) -> None:
    """Close the request's connection, if one was opened."""
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def check_access_token() -> None:
    """Reject requests without the access token, if one is configured.

    On Android every app on the phone can reach a localhost server; without the token it could use the Gemini key.
    """
    expected = settings().access_token
    if expected is None:
        return
    if not hmac.compare_digest(request.cookies.get(ACCESS_COOKIE, "").encode(), expected.encode()):
        abort(403, description="Access denied.")


def require_session(session_id: int, kind: Kind | None = None) -> dict[str, Any]:
    """The session, or a 404 response if it does not exist or belongs to another function than `kind`."""
    session = session_repo.get_session(db(), session_id)
    if session is None or (kind is not None and session["kind"] != kind):
        abort(404, description="Session not found.")
    return session


def json_body() -> dict[str, Any]:
    """The JSON object sent with the request; empty if there is none."""
    body: Any = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def json_error(status: int, message: str) -> tuple[Response, int]:
    """A JSON error response `{"error": message}`."""
    return jsonify({"error": message}), status


def register_error_handlers(app: Flask) -> None:
    """Return JSON for all HTTP errors under /api and log unexpected exceptions."""

    @app.errorhandler(HTTPException)
    def handle_http(exc: HTTPException) -> tuple[Response, int]:
        if exc.code == 413:
            return json_error(413, "The upload is too large.")
        return json_error(exc.code or 500, exc.description or exc.name)

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception) -> tuple[Response, int]:
        logger.exception("Unhandled error: %s", exc)
        return json_error(500, "An unexpected error occurred.")
