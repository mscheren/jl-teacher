"""JL Teacher web app. Start with `uv run jl-teacher`."""

import logging
from collections.abc import Callable
from dataclasses import replace

from flask import Flask

from jl_teacher.alerts import AlertPlatform, Alerts
from jl_teacher.config import Settings, load_settings
from jl_teacher.db import init_db
from jl_teacher.dictionary.client import Dictionary, JotobaClient
from jl_teacher.llm.capabilities import CapabilityMemory
from jl_teacher.llm.client import LLMClient, OpenAICompatibleClient, llm_endpoint
from jl_teacher.runtime import Runtime, RuntimeHolder
from jl_teacher.secret_store import FileSecretStore, SecretStore
from jl_teacher.services.settings import SettingsService
from jl_teacher.settings_store import SettingsStore
from jl_teacher.speech.synthesis import EdgeSynthesizer, SpeechSynthesizer
from jl_teacher.speech.transcription import Transcriber, create_transcriber
from jl_teacher.web import alerts as alerts_api
from jl_teacher.web import (
    cancellation,
    chat,
    common,
    conversation,
    correction,
    drive_login,
    focus,
    impressions,
    lookup,
    pages,
    render,
    responses,
    sessions,
    speech,
    suggestions,
    transfer,
)
from jl_teacher.web import settings as settings_api
from jl_teacher.web import storage as storage_api

MAX_ATTACHMENTS = 4  # chat images per message; also sizes the request limit


def create_app(  # pylint: disable=too-many-arguments,too-many-positional-arguments  # one per service
    settings: Settings | None = None,
    llm: LLMClient | None = None,
    dictionary: Dictionary | None = None,
    synthesizer: SpeechSynthesizer | None = None,
    transcriber: Transcriber | None = None,
    secrets: SecretStore | None = None,
    alerts: AlertPlatform | None = None,
    open_browser: Callable[[str], None] | None = None,
) -> Flask:
    """Build the Flask app.

    Args:
        settings: Defaults to `load_settings()` (reads .env). Values stored in the UI take precedence.
        llm: Defaults to the client for the endpoint in the settings; tests pass a fake.
        dictionary: Defaults to the Jotoba client; tests pass a fake.
        synthesizer: Defaults to Edge TTS; tests pass a fake.
        transcriber: Defaults to the service in the settings; tests pass a fake.
        secrets: Store for the API keys from the UI. Defaults to a file next to the database.
        alerts: Alarms and notifications of the platform. Without it, there are only hints in the app.
        open_browser: Opens the login page of a storage outside of the app. Defaults to the window of the app.

    Returns:
        The app with an initialized database.

    Raises:
        ConfigError: If the settings are invalid.
        MigrationError: If the database cannot be used.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = settings or load_settings()
    if alerts:
        settings = replace(settings, has_alerts=True)
    secrets = secrets or FileSecretStore(settings.db_path.parent)
    service = SettingsService(settings, SettingsStore(settings.db_path.parent), secrets)
    memory = CapabilityMemory()

    def _build_runtime(current: Settings) -> Runtime:
        return Runtime(
            settings=current,
            llm=llm or OpenAICompatibleClient(llm_endpoint(current), memory=memory),
            transcriber=(current.speech_service != "off" and transcriber) or create_transcriber(current),
            dictionary=dictionary or JotobaClient(current),
        )

    init_db(settings.db_path)
    app = Flask(__name__)
    app.json = responses.TranslatingJson(app)
    # up to MAX_ATTACHMENTS chat images or one recording, plus form overhead
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 + max(
        settings.max_upload_bytes * MAX_ATTACHMENTS, settings.max_recording_bytes
    )
    app.config["MAX_ATTACHMENTS"] = MAX_ATTACHMENTS
    # a website could otherwise reach the app through a host name that it points to this computer (DNS rebinding)
    app.config["TRUSTED_HOSTS"] = list(responses.LOCAL_HOSTS)
    app.extensions[common.RUNTIME_KEY] = runtime = RuntimeHolder(service.effective, _build_runtime)
    app.extensions[common.SETTINGS_KEY] = service
    app.extensions[common.CAPABILITIES_KEY] = memory
    app.extensions[common.SYNTHESIZER_KEY] = synthesizer or EdgeSynthesizer()
    app.extensions[cancellation.EXTENSION_KEY] = cancellation.Cancellations()
    app.extensions[chat.EXTENSION_KEY] = chat.AnsweredQuestions()
    app.before_request(responses.check_origin)
    app.before_request(responses.check_access_token)
    app.context_processor(responses.page_texts)
    app.teardown_appcontext(common.close_db)
    synchronizer = storage_api.init_app(app, runtime, service, open_browser)
    app.extensions[common.ALERTS_KEY] = Alerts(alerts, runtime, synchronizer.run_and_wait) if alerts else None
    responses.register_error_handlers(app)
    for module in (
        pages,
        sessions,
        render,
        correction,
        conversation,
        suggestions,
        lookup,
        impressions,
        speech,
        chat,
        cancellation,
        transfer,
        settings_api,
        focus,
        alerts_api,
        storage_api,
        drive_login,
    ):
        app.register_blueprint(module.bp)
    return app
