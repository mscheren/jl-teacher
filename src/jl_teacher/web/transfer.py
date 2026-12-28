"""Export and import of all sessions as a file."""

import shutil
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from flask import Blueprint, Response, jsonify, request, send_file

from jl_teacher.repository.transfer import TransferError, export_sessions, import_sessions
from jl_teacher.web.common import settings
from jl_teacher.web.responses import json_error

bp = Blueprint("transfer", __name__, url_prefix="/api")

MAX_IMPORT_BYTES = 2 * 1024**3


@bp.get("/export")
def export_file() -> Response:
    """All sessions as a file. The Android app downloads it itself (SessionExport.kt).

    Returns:
        The database file as a download.

    Raises:
        BaseException: Whatever fails. The temporary files are removed before.
    """
    folder = mkdtemp(prefix="jl-teacher-")
    clean_up = partial(shutil.rmtree, folder, ignore_errors=True)
    try:
        path = Path(folder) / "export.db"
        export_sessions(settings().db_path, path)
        name = f"jl-teacher-{date.today().isoformat()}.db"
        response = send_file(path, mimetype="application/octet-stream", as_attachment=True, download_name=name)
    except BaseException:
        clean_up()
        raise
    response.headers["Cache-Control"] = "no-store"
    response.direct_passthrough = False  # otherwise the clean-up is not called
    response.call_on_close(clean_up)
    return response


@bp.post("/import")
def import_file() -> Response | tuple[Response, int]:
    """Add the sessions of an export. Body: the file.

    Returns:
        `{"added": int, "skipped": int}`, or status 400 if the file is not usable.
    """
    request.max_content_length = MAX_IMPORT_BYTES
    with TemporaryDirectory(prefix="jl-teacher-", ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "import.db"
        with path.open("wb") as file:
            shutil.copyfileobj(request.stream, file, 1024 * 1024)
        try:
            return jsonify(import_sessions(settings().db_path, path))
        except TransferError as exc:
            return json_error(400, exc.text)
