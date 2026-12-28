"""Render API: upload and recognize the session image, serve stored images."""

import logging

from flask import Blueprint, Response, request
from werkzeug.datastructures import FileStorage

from jl_teacher.catalogue import Text
from jl_teacher.images import ImageData, ImageError, validate_image
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import renders
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.recognition import set_session_render
from jl_teacher.web.common import assistant, db, dictionary, settings
from jl_teacher.web.payloads import commit_result
from jl_teacher.web.responses import json_error, reject, require_session, revalidated

logger = logging.getLogger(__name__)

bp = Blueprint("render", __name__, url_prefix="/api/sessions/<int:session_id>")


def read_upload(file: FileStorage) -> ImageData:
    """Read and validate an uploaded file.

    Args:
        file: The file from the form.

    Returns:
        The validated image.

    Raises:
        ImageError: If the file is not a supported image or too large.
    """
    limit = settings().max_upload_bytes
    return validate_image(file.stream.read(limit + 1), limit)


@bp.post("/render")
def upload_render(session_id: int) -> Response | tuple[Response, int]:
    """Recognize an uploaded image and make it the render of the session (replaces an existing one).

    Form field: `image`. The previous render stays untouched if validation or recognition fails, and is kept as it is
    when the same image is uploaded again.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload, or an error as JSON.
    """
    require_session(session_id, Kind.KANJI)
    file = request.files.get("image")
    if file is None:
        return json_error(400, Text("image.missing"))
    try:
        image = read_upload(file)
    except ImageError as exc:
        return json_error(400, exc.text)
    conn = db()
    try:
        set_session_render(conn, assistant(), dictionary(), session_id, image)
    except LLMError as exc:
        return json_error(502, exc.text)
    return commit_result(session_id)


@bp.get("/images/<int:image_id>")
def get_image(session_id: int, image_id: int) -> Response:
    """Serve an image of the session with the MIME type detected at upload.

    Args:
        session_id: The id of the session.
        image_id: The id of the image.

    Returns:
        The image, or status 404.
    """
    image = renders.get_image(db(), session_id, image_id)
    if image is None:
        reject(404, Text("image.not_found"))
    return revalidated(image.sha256, image.mime, lambda: image.data)
