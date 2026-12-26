"""Settings API. Only for the browser on the same computer, because the settings decide where the API key is sent."""

from flask import Blueprint, Response, abort, jsonify, request
from pydantic import ValidationError

from jl_teacher.files import StoreError
from jl_teacher.services.settings import SettingsUpdate
from jl_teacher.web.common import apply_settings, is_local_request, json_error, settings_service

bp = Blueprint("settings", __name__, url_prefix="/api/settings")

ONLY_LOCAL = "The settings are only available on the computer that runs the app, at the address 127.0.0.1."


@bp.before_request
def check_local() -> None:
    """Reject requests from other devices."""
    if not is_local_request():
        abort(403, description=ONLY_LOCAL)


def _field_errors(exc: ValidationError) -> Response:
    """`{"error": str, "fields": {name: message}}` with names like `llm.chat.model`."""
    errors = exc.errors(include_url=False, include_input=False)
    fields = {".".join(str(part) for part in error["loc"]): error["msg"] for error in errors}
    return jsonify({"error": "The settings are not valid. Nothing was saved.", "fields": fields})


@bp.get("")
def get_settings() -> Response:
    """The stored values and the ones from .env as SettingsState. The key itself is never sent."""
    return jsonify(settings_service().state())


@bp.put("")
def put_settings() -> Response | tuple[Response, int]:
    """Store new values, all or none. Body: SettingsUpdate. Returns the new state."""
    try:
        settings_service().update(SettingsUpdate.model_validate(request.get_json(silent=True)))
    except ValidationError as exc:
        return _field_errors(exc), 400
    except StoreError as exc:
        return json_error(500, str(exc))
    apply_settings()
    return get_settings()


@bp.post("/discard")
def discard() -> Response | tuple[Response, int]:
    """Give up stored settings that cannot be read. Their files are kept as copies. Returns the new state."""
    try:
        settings_service().discard()
    except StoreError as exc:
        return json_error(500, str(exc))
    apply_settings()
    return get_settings()
