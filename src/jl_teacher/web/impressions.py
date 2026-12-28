"""Impressions API: list, add, change and practise again. They are deleted like all sessions."""

from typing import Any

from flask import Blueprint, Response, jsonify, request

from jl_teacher.catalogue import Text
from jl_teacher.db import transaction
from jl_teacher.images import ImageError
from jl_teacher.llm.errors import InvalidRequestError, LLMError, UnusableAnswerError
from jl_teacher.repository.impressions import Impression, Source, get_impression, list_impressions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.impressions import MAX_TEXT_LENGTH, ChangeError, add_photo, add_text, change, practise_again
from jl_teacher.services.photo_reading import READING_LOCK, read_photo
from jl_teacher.text import clean_text
from jl_teacher.web.common import assistant, db
from jl_teacher.web.payloads import commit_result, session_payload
from jl_teacher.web.render import read_upload
from jl_teacher.web.responses import json_body, json_error, reject, require_session

bp = Blueprint("impressions", __name__, url_prefix="/api")

MAX_NOTE_LENGTH = 500
LONG_NOTE = Text("impression.long_note", limit=MAX_NOTE_LENGTH)
LONG_TEXT = Text("error.long_text", limit=MAX_TEXT_LENGTH)
TEXT_SOURCES: dict[str, Source] = {"text": "text", "voice": "voice"}


def _read(raw: Any, max_length: int, too_long: Text) -> str:
    """A text of the request, which can be empty. Responds with an error if it is too long."""
    if not isinstance(raw, str):
        reject(400, Text("impression.not_a_text"))
    text = clean_text(raw)
    if len(text) > max_length:
        reject(400, too_long)
    return text


def _require_impression(session_id: int) -> Impression:
    require_session(session_id, Kind.IMPRESSION)
    impression = get_impression(db(), session_id)
    if impression is None:
        raise RuntimeError(f"Session {session_id} has no impression")
    return impression


@bp.get("/impressions")
def get_impressions() -> Response:
    """All impressions.

    Returns:
        `{"impressions": [SessionPayload]}`, newest first.
    """
    conn = db()
    conn.execute("BEGIN")  # so that no impression is deleted in the meantime
    try:
        return jsonify({"impressions": [session_payload(session_id) for session_id in list_impressions(conn)]})
    finally:
        conn.rollback()


@bp.post("/impressions")
def post_impression() -> tuple[Response, int]:
    """Add an impression as a new session.

    Form fields: either `image` or `text` with `source` ("text" or "voice"), and optionally `note`.

    Returns:
        The session as SessionPayload with status 201.
    """
    note = _read(request.form.get("note", ""), MAX_NOTE_LENGTH, LONG_NOTE)
    text = _read(request.form.get("text", ""), MAX_TEXT_LENGTH, LONG_TEXT)
    file = request.files.get("image")
    if (file is None) == (not text):
        return json_error(400, Text("impression.image_or_text"))
    conn = db()
    if file is not None:
        try:
            image = read_upload(file)
        except ImageError as exc:
            return json_error(400, exc.text)
        session_id = add_photo(conn, image, note)
    else:
        source = TEXT_SOURCES.get(request.form.get("source", "text"))
        if source is None:
            return json_error(400, Text("impression.unknown_source", sources=", ".join(TEXT_SOURCES)))
        session_id = add_text(conn, text, source, note)
    conn.commit()
    return jsonify(session_payload(session_id)), 201


@bp.patch("/sessions/<int:session_id>/impression")
def patch_impression(session_id: int) -> Response | tuple[Response, int]:
    """Change an impression. Body: `{"text": str, "note": str}`, a missing field stays as it is.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload.
    """
    body = json_body()
    text = _read(body["text"], MAX_TEXT_LENGTH, LONG_TEXT) if "text" in body else None
    note = _read(body["note"], MAX_NOTE_LENGTH, LONG_NOTE) if "note" in body else None
    try:
        with transaction(db()):
            change(db(), session_id, _require_impression(session_id), text, note)
    except ChangeError as exc:
        return json_error(400, exc.text)
    return jsonify(session_payload(session_id))


@bp.post("/sessions/<int:session_id>/impression/again")
def post_again(session_id: int) -> Response:
    """Let the learning focus use an impression again.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload.
    """
    with transaction(db()):
        practise_again(db(), session_id, _require_impression(session_id))
    return jsonify(session_payload(session_id))


@bp.post("/sessions/<int:session_id>/impression/reading")
def post_reading(session_id: int) -> Response | tuple[Response, int]:
    """Read the photo of an impression. A photo that was read already stays as it is.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload. If it fails, the photo stays unread: status 422 if only this photo is concerned,
        502 if the provider has a problem.
    """
    _require_impression(session_id)
    with READING_LOCK:
        try:
            read_photo(db(), assistant(), session_id)
        except LLMError as exc:
            return json_error(422 if isinstance(exc, (InvalidRequestError, UnusableAnswerError)) else 502, exc.text)
        return commit_result(session_id)
