"""Request-scoped helpers shared by the blueprints: DB connection, settings, clients, access check, errors."""

import hashlib
import hmac
import ipaddress
import logging
import sqlite3
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import urlsplit

from flask import Flask, Response, abort, current_app, g, jsonify, request
from werkzeug.exceptions import HTTPException

from jl_teacher.alerts import Alerts
from jl_teacher.catalogue import catalogue
from jl_teacher.config import Settings
from jl_teacher.db import connect
from jl_teacher.dictionary.client import Dictionary
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.capabilities import CapabilityMemory
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind, Session
from jl_teacher.runtime import Runtime, RuntimeHolder
from jl_teacher.services.settings import SettingsService
from jl_teacher.speech.synthesis import SpeechSynthesizer
from jl_teacher.speech.transcription import Transcriber
from jl_teacher.text import clean_text
from jl_teacher.web.cancellation import CancellableLLM

logger = logging.getLogger(__name__)

RUNTIME_KEY = "jl_runtime"
SETTINGS_KEY = "jl_settings"
ALERTS_KEY = "jl_alerts"
SYNTHESIZER_KEY = "jl_synthesizer"
CAPABILITIES_KEY = "jl_capabilities"
LOCAL_HOSTS = ("localhost", "127.0.0.1")
ACCESS_COOKIE = "jl_token"
WITHOUT_TOKEN = ("drive_login.finish_login",)  # endpoints for the browser of the phone, which has no cookie
SESSION_NOT_FOUND = "Session not found."


def runtime_holder(app: Flask) -> RuntimeHolder:
    """The runtime of an app, also for use outside of a request."""
    return cast(RuntimeHolder, app.extensions[RUNTIME_KEY])


def alerts() -> Alerts | None:
    """The alarms and notifications, None if the platform has none."""
    return cast(Alerts | None, current_app.extensions.get(ALERTS_KEY))


def apply_settings() -> None:
    """Use the changed settings for the alarms, and from the next request on."""
    runtime_holder(current_app).replace()
    if service := alerts():
        service.plan()


def settings_service() -> SettingsService:
    """Access to the settings from the UI."""
    return cast(SettingsService, current_app.extensions[SETTINGS_KEY])


def capability_memory() -> CapabilityMemory:
    """What the models accept, shared by all LLM clients."""
    return cast(CapabilityMemory, current_app.extensions[CAPABILITIES_KEY])


def _runtime() -> Runtime:
    """The runtime from the start of the current request."""
    if "runtime" not in g:
        g.runtime = runtime_holder(current_app).current()
    return cast(Runtime, g.runtime)


def settings() -> Settings:
    """The app's settings."""
    return _runtime().settings


def assistant() -> Assistant:
    """The model with the settings of the app.

    Returns:
        An assistant that sends nothing more after the current request was cancelled.
    """
    runtime = _runtime()
    return Assistant(CancellableLLM(runtime.llm), runtime.settings)


def page_texts() -> dict[str, Any]:
    """The values that every template gets.

    Returns:
        `t(key, **values)` for the texts of the interface, and `language` with the code of the language.
    """
    texts = catalogue()
    return {"t": texts.text, "language": texts.language}


def dictionary() -> Dictionary:
    """The app's dictionary client."""
    return _runtime().dictionary


def synthesizer() -> SpeechSynthesizer:
    """The app's text to speech service."""
    return cast(SpeechSynthesizer, current_app.extensions[SYNTHESIZER_KEY])


def transcriber() -> Transcriber | None:
    """The app's speech to text service, None if it is switched off."""
    return _runtime().transcriber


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


def check_origin() -> None:
    """Reject requests that a page of another website sends. Browsers name that website in the `Origin` header."""
    origin = request.headers.get("Origin")
    if origin is not None and urlsplit(origin).netloc != request.host:
        abort(403, description="Requests from other websites are not allowed.")


def is_local_request() -> bool:
    """True if the browser runs on the same computer and opened the app through one of LOCAL_HOSTS.

    The name matters with `--host`: a website could otherwise point its own name to this computer (DNS rebinding).
    """
    try:
        address = ipaddress.ip_address(request.remote_addr or "")
    except ValueError:
        return False
    mapped = address.ipv4_mapped if isinstance(address, ipaddress.IPv6Address) else None
    return (mapped or address).is_loopback and urlsplit(f"//{request.host}").hostname in LOCAL_HOSTS


def check_access_token() -> None:
    """Reject requests without the access token, if one is configured.

    On Android every app on the phone can reach a localhost server; without the token it could use the API key.
    """
    expected = settings().access_token
    if expected is None or request.endpoint in WITHOUT_TOKEN:
        return
    if not hmac.compare_digest(request.cookies.get(ACCESS_COOKIE, "").encode(), expected.encode()):
        abort(403, description="Access denied.")


def require_session(session_id: int, kind: Kind | None = None) -> Session:
    """The session, or a 404 response if it does not exist or belongs to another function than `kind`."""
    session = session_repo.get_session(db(), session_id)
    if session is None or (kind is not None and session["kind"] != kind):
        abort(404, description=SESSION_NOT_FOUND)
    return session


def json_body() -> dict[str, Any]:
    """The JSON object sent with the request; empty if there is none."""
    body: Any = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def read_text(max_length: int) -> str:
    """The value of `text` in the JSON body. Responds with an error if it is missing or too long."""
    raw = json_body().get("text")
    text = clean_text(raw) if isinstance(raw, str) else ""
    if not text:
        abort(400, description="The text is empty.")
    if len(text) > max_length:
        abort(400, description=f"The text must not be longer than {max_length} characters.")
    return text


def revalidated(key: str, mimetype: str, load: Callable[[], bytes]) -> Response:
    """Binary data that the browser caches, but asks for on every use, because ids start again in a new database.

    Args:
        key: Identifies the content (not the address).
        mimetype: MIME type of the data.
        load: Creates the data. Not called if the browser has it already.
    """
    etag = hashlib.sha256(key.encode()).hexdigest()
    response = Response(status=304) if request.if_none_match.contains(etag) else Response(load(), mimetype=mimetype)
    response.set_etag(etag)
    response.headers["Cache-Control"] = "private, no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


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

    @app.errorhandler(sqlite3.IntegrityError)
    def handle_integrity(exc: sqlite3.IntegrityError) -> tuple[Response, int]:
        if exc.sqlite_errorname == "SQLITE_CONSTRAINT_FOREIGNKEY":  # deleted while the request was running
            return json_error(404, SESSION_NOT_FOUND)
        return handle_unexpected(exc)

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception) -> tuple[Response, int]:
        logger.exception("Unhandled error: %s", exc)
        return json_error(500, "An unexpected error occurred.")
