"""Settings API. Only for the browser on the same computer, because the settings decide where the API key is sent."""

from datetime import UTC, datetime

from flask import Blueprint, Response, jsonify, request
from pydantic import ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.llm.client import OpenAICompatibleClient, llm_endpoint
from jl_teacher.llm.errors import InvalidKeyError, LLMError
from jl_teacher.llm.models import list_models
from jl_teacher.repository import reminders
from jl_teacher.services.connection_test import ConnectionTest
from jl_teacher.services.settings import IncompleteSettings, KeyUpdate, ProfileUpdate, SettingsUpdate
from jl_teacher.speech.transcription import create_transcriber
from jl_teacher.web.cancellation import CancellableLLM, CancellableTranscriber
from jl_teacher.web.common import alerts, apply_settings, capability_memory, db, settings, settings_service
from jl_teacher.web.responses import is_local_request, json_error, reject, validation_text

bp = Blueprint("settings", __name__, url_prefix="/api/settings")

ONLY_LOCAL = Text("settings.only_local")
INVALID = Text("settings.invalid")
INVALID_VALUE = Text("settings.invalid_value")


@bp.before_request
def check_local() -> None:
    """Reject requests from other devices."""
    if not is_local_request():
        reject(403, ONLY_LOCAL)


def _update() -> SettingsUpdate:
    return SettingsUpdate.model_validate(request.get_json(silent=True))


@bp.errorhandler(IncompleteSettings)
@bp.errorhandler(ValidationError)
def _field_errors(exc: ValidationError | IncompleteSettings) -> tuple[Response, int]:
    """`{"error": str, "fields": {name: message}}` with names like `llm.chat.model`."""
    if isinstance(exc, IncompleteSettings):
        fields = exc.fields
    else:
        errors = exc.errors(include_url=False, include_input=False)
        fields = {".".join(map(str, error["loc"])): validation_text(error, INVALID_VALUE) for error in errors}
    return jsonify({"error": INVALID, "fields": fields}), 400


@bp.errorhandler(StoreError)
def _store_error(exc: StoreError) -> tuple[Response, int]:
    return json_error(500, exc.text)


@bp.get("")
def get_settings() -> Response:
    """The stored values and the ones from .env.

    Returns:
        A SettingsState, which never contains a key.
    """
    return jsonify(settings_service().state())


@bp.put("")
def put_settings() -> Response:
    """Store the values, all or none, and use the provider. Body: SettingsUpdate.

    Returns:
        The new state as SettingsState.
    """
    update = _update()
    settings_service().update(update)
    old = settings().reminders
    if update.reminders != old:  # times that have already passed do not count as missed
        reminders.restart(db(), datetime.now(UTC))
        db().commit()
    apply_settings()
    service = alerts()
    if service and update.reminders.is_on and not old.is_on:
        service.ask()
    return get_settings()


@bp.put("/profile")
def put_profile() -> Response:
    """Store language and level of the learner. Body: ProfileUpdate.

    Returns:
        The new state as SettingsState.
    """
    settings_service().set_profile(ProfileUpdate.model_validate(request.get_json(silent=True)))
    apply_settings()
    return get_settings()


@bp.put("/key")
def put_key() -> Response | tuple[Response, int]:
    """Check a key with the list of models of its provider, then store it and use the provider. Body: KeyUpdate.

    Returns:
        The new state as SettingsState, or status 502 if the provider refuses the key. Then nothing is stored.
    """
    update = KeyUpdate.model_validate(request.get_json(silent=True))
    endpoint = llm_endpoint(settings_service().draft_key(update))
    try:
        list_models(endpoint)
    except InvalidKeyError:
        return json_error(502, Text("setup.key_refused", provider=endpoint.label))
    except LLMError as exc:
        return json_error(502, exc.text)
    settings_service().set_key(update)
    apply_settings()
    return get_settings()


@bp.post("/reset")
def reset() -> Response:
    """Remove all values and keys.

    Returns:
        The new state as SettingsState.
    """
    settings_service().reset()
    apply_settings()
    return get_settings()


@bp.post("/discard")
def discard() -> Response:
    """Give up stored settings that cannot be read. Their files are kept as copies.

    Returns:
        The new state as SettingsState.
    """
    settings_service().discard()
    apply_settings()
    return get_settings()


@bp.post("/models")
def get_models() -> Response | tuple[Response, int]:
    """The models that a provider offers. Nothing is stored. Body: SettingsUpdate.

    Returns:
        `{"models": [str]}`, or status 502 if the request to the provider fails.
    """
    draft = settings_service().draft(_update(), needs_model=False)
    try:
        return jsonify({"models": list_models(llm_endpoint(draft))})
    except LLMError as exc:
        return json_error(502, exc.text)


@bp.post("/test")
def test_connection() -> Response:
    """Test the values. Nothing is stored. Body: SettingsUpdate.

    Returns:
        `{"checks": [Check]}`, see `ConnectionTest.run`.
    """
    draft = settings_service().draft(_update())
    memory = capability_memory()
    client = CancellableLLM(OpenAICompatibleClient(llm_endpoint(draft), memory=memory))
    service = create_transcriber(draft)
    transcriber = CancellableTranscriber(service) if service else None
    return jsonify({"checks": ConnectionTest(client, transcriber, memory, draft).run()})
