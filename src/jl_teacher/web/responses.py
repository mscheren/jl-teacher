"""Texts, errors, checks and values of the requests, shared by the blueprints."""

import hashlib
import hmac
import ipaddress
import logging
import sqlite3
from collections.abc import Callable
from typing import Any, NoReturn
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, make_response, request
from flask.json.provider import DefaultJSONProvider
from pydantic_core import ErrorDetails
from werkzeug.exceptions import HTTPException

from jl_teacher.catalogue import Catalogue, Text, UserError, catalogue
from jl_teacher.llm.providers import PROVIDERS, SETUP_PROVIDER
from jl_teacher.repository import sessions as session_repo
from jl_teacher.repository.sessions import Kind, Session
from jl_teacher.text import clean_text
from jl_teacher.web.common import db, settings

logger = logging.getLogger(__name__)

LOCAL_HOSTS = ("localhost", "127.0.0.1")
ACCESS_COOKIE = "jl_token"
WITHOUT_TOKEN = ("drive_login.finish_login",)  # endpoints for the browser of the phone, which has no cookie
SESSION_NOT_FOUND = Text("error.no_session")
HTTP_ERRORS = {404: Text("error.no_address"), 413: Text("error.upload_too_large")}

KEY_PROBLEMS = ("model.no_key", "model.invalid_key", "model.no_access")


def _texts() -> Catalogue:
    """The texts in the language of the interface."""
    return catalogue(settings().language)


def translated(text: Text) -> str:
    """The words to show for a text.

    Args:
        text: The text, for example of an error.

    Returns:
        The text in the language of the interface.
    """
    return _texts().render(text)


def page_texts() -> dict[str, Any]:
    """The values that every template gets.

    Returns:
        `t(key, **values)` for the texts of the interface, `texts` with all of them for JavaScript, and `language` with
        the code of the language.
    """
    texts = _texts()
    return {"t": texts.text, "texts": texts.entries, "language": texts.language}


class TranslatingJson(DefaultJSONProvider):
    """Writes every Text in the language of the interface."""

    sort_keys = False  # keep Kanji in order of appearance

    @staticmethod
    def default(o: Any) -> Any:
        """The value to write for an object that JSON does not know.

        Args:
            o: The object.

        Returns:
            The sentence of a Text, or what Flask writes for the object.
        """
        return translated(o) if isinstance(o, Text) else DefaultJSONProvider.default(o)


def key_page() -> str:
    """Where the user can enter a key for the language model.

    Returns:
        The name of a page as in router.js. The guided setup would replace any other provider.
    """
    return "setup" if settings().llm_provider == SETUP_PROVIDER else "settings"


def solution(text: Text) -> dict[str, str]:
    """Where the user can solve an error.

    Args:
        text: The text of the error.

    Returns:
        `{"page": str}` with the name of a page as in router.js, empty if no page solves the error.
    """
    if text.key not in KEY_PROBLEMS or not is_local_request():
        return {}
    used, provider = settings(), text.values.get("provider")
    # Otherwise it is the key for speech to text
    is_for_model = provider == PROVIDERS[used.llm_provider].label if provider else not used.llm_api_key
    return {"page": key_page() if is_for_model else "settings"}


def json_error(status: int, text: Text) -> tuple[Response, int]:
    """A JSON error response.

    Args:
        status: The HTTP status.
        text: What the user reads.

    Returns:
        `{"error": str}` in the language of the interface, with `solution()`, and the status.
    """
    return jsonify({"error": text} | solution(text)), status


def reject(status: int, text: Text) -> NoReturn:
    """End the request with an error.

    Args:
        status: The HTTP status.
        text: What the user reads.

    Raises:
        HTTPException: Always. It contains the response of `json_error()`.
    """
    abort(make_response(json_error(status, text)))


def read_flag(name: str) -> bool:
    """A value of the JSON body.

    Args:
        name: Its name.

    Returns:
        The value. Responds with status 400 if it is missing or not a boolean.
    """
    value = json_body().get(name)
    if not isinstance(value, bool):
        reject(400, Text("error.request", status=400))
    return value


def validation_text(error: ErrorDetails, default: Text) -> Text:
    """The text about a value that Pydantic rejected.

    Args:
        error: One of the errors in `ValidationError.errors()`, with its context.
        default: The text for errors without an own one.

    Returns:
        The text of an InvalidValueError, a text about the length, or `default`.
    """
    context = error.get("ctx", {})
    cause = context.get("error")
    if isinstance(cause, UserError):
        return cause.text
    if error["type"] == "string_too_long":
        return Text("error.long_text", limit=context["max_length"])
    return default


def register_error_handlers(app: Flask) -> None:
    """Return JSON for all HTTP errors under /api and log unexpected exceptions.

    Args:
        app: The app.
    """

    @app.errorhandler(HTTPException)
    def _handle_http(exc: HTTPException) -> tuple[Response, int]:
        status = exc.code or 500
        logger.info("Request rejected: %s", exc)
        return json_error(status, HTTP_ERRORS.get(status, Text("error.request", status=status)))

    @app.errorhandler(sqlite3.IntegrityError)
    def _handle_integrity(exc: sqlite3.IntegrityError) -> tuple[Response, int]:
        if exc.sqlite_errorname == "SQLITE_CONSTRAINT_FOREIGNKEY":  # deleted while the request was running
            return json_error(404, SESSION_NOT_FOUND)
        return _handle_unexpected(exc)

    @app.errorhandler(Exception)
    def _handle_unexpected(exc: Exception) -> tuple[Response, int]:
        logger.exception("Unhandled error: %s", exc)
        return json_error(500, Text("error.unexpected"))


def check_origin() -> None:
    """Reject requests that a page of another website sends. Browsers name that website in the `Origin` header."""
    origin = request.headers.get("Origin")
    if origin is not None and urlsplit(origin).netloc != request.host:
        reject(403, Text("error.other_website"))


def is_local_request() -> bool:
    """Whether the browser runs on this computer.

    The name matters with `--host`: a website could otherwise point its own name to this computer (DNS rebinding).

    Returns:
        True if the address is local and the host is one of LOCAL_HOSTS.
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
        reject(403, Text("error.no_access"))


def require_session(session_id: int, kind: Kind | None = None) -> Session:
    """A session that has to exist. Responds with status 404 otherwise.

    Args:
        session_id: The id of the session.
        kind: The function to which it has to belong. None: any.

    Returns:
        The session.
    """
    session = session_repo.get_session(db(), session_id)
    if session is None or (kind is not None and session["kind"] != kind):
        reject(404, SESSION_NOT_FOUND)
    return session


def json_body() -> dict[str, Any]:
    """The JSON object of the request.

    Returns:
        The object, empty if there is none.
    """
    body: Any = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def read_text(max_length: int) -> str:
    """The value of `text` in the JSON body. Responds with status 400 if it is missing or too long.

    Args:
        max_length: The maximum number of characters.

    Returns:
        The text in the form of `clean_text`.
    """
    raw = json_body().get("text")
    text = clean_text(raw) if isinstance(raw, str) else ""
    if not text:
        reject(400, Text("error.empty_text"))
    if len(text) > max_length:
        reject(400, Text("error.long_text", limit=max_length))
    return text


def revalidated(key: str, mimetype: str, load: Callable[[], bytes]) -> Response:
    """Binary data that the browser caches, but asks for on every use, because ids start again in a new database.

    Args:
        key: Identifies the content (not the address).
        mimetype: MIME type of the data.
        load: Creates the data. Not called if the browser has it already.

    Returns:
        The data, or status 304 if the browser has it already.
    """
    etag = hashlib.sha256(key.encode()).hexdigest()
    response = Response(status=304) if request.if_none_match.contains(etag) else Response(load(), mimetype=mimetype)
    response.set_etag(etag)
    response.headers["Cache-Control"] = "private, no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
