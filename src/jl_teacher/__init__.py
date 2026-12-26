"""JL Teacher web app. Start with `uv run jl-teacher`."""

import logging

from flask import Flask

from jl_teacher.config import Settings, load_settings, merge_stored
from jl_teacher.db import init_db
from jl_teacher.dictionary.client import JotobaClient, KanjiDictionary
from jl_teacher.files import StoreError
from jl_teacher.llm.client import GeminiClient, LLMClient
from jl_teacher.secret_store import FileSecretStore
from jl_teacher.settings_store import SettingsStore
from jl_teacher.speech.synthesis import EdgeSynthesizer, SpeechSynthesizer
from jl_teacher.speech.transcription import GeminiTranscriber, Transcriber
from jl_teacher.web import (
    cancellation,
    chat,
    common,
    conversation,
    correction,
    pages,
    render,
    sessions,
    speech,
    transfer,
)

MAX_ATTACHMENTS = 4  # chat images per message; also sizes the request limit
LOCAL_HOSTS = ("localhost", "127.0.0.1")

logger = logging.getLogger(__name__)


def _with_stored(settings: Settings) -> Settings:
    """The settings with the values from the UI, or unchanged if these cannot be read."""
    folder = settings.db_path.parent
    try:
        return merge_stored(settings, SettingsStore(folder).load(), FileSecretStore(folder))
    except StoreError as exc:
        logger.error("The settings from the UI are not used: %s", exc)
        return settings


def create_app(
    settings: Settings | None = None,
    llm: LLMClient | None = None,
    dictionary: KanjiDictionary | None = None,
    synthesizer: SpeechSynthesizer | None = None,
    transcriber: Transcriber | None = None,
) -> Flask:
    """Build the Flask app.

    Args:
        settings: Defaults to `load_settings()` (reads .env). Values stored in the UI take precedence.
        llm: Defaults to the Gemini client; tests pass a fake.
        dictionary: Defaults to the Jotoba client; tests pass a fake.
        synthesizer: Defaults to Edge TTS; tests pass a fake.
        transcriber: Defaults to Gemini Transcribe; tests pass a fake.

    Raises:
        ConfigError: If the settings are invalid.
        MigrationError: If the database cannot be used.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = _with_stored(settings or load_settings())
    init_db(settings.db_path)
    app = Flask(__name__)
    app.json.sort_keys = False  # type: ignore[attr-defined]  # keep Kanji in order of appearance
    # up to MAX_ATTACHMENTS chat images or one recording, plus form overhead
    largest = max(settings.max_upload_bytes * MAX_ATTACHMENTS, settings.max_recording_bytes)
    app.config["MAX_CONTENT_LENGTH"] = largest + 1024 * 1024
    app.config["MAX_ATTACHMENTS"] = MAX_ATTACHMENTS
    # a website could otherwise reach the app through a host name that it points to this computer (DNS rebinding)
    app.config["TRUSTED_HOSTS"] = list(LOCAL_HOSTS)
    app.extensions[common.SETTINGS_KEY] = settings
    app.extensions[common.LLM_KEY] = llm or GeminiClient(settings)
    app.extensions[common.DICTIONARY_KEY] = dictionary or JotobaClient(settings)
    app.extensions[common.SYNTHESIZER_KEY] = synthesizer or EdgeSynthesizer()
    app.extensions[common.TRANSCRIBER_KEY] = transcriber or GeminiTranscriber(settings)
    app.extensions[cancellation.EXTENSION_KEY] = cancellation.Cancellations()
    app.extensions[chat.EXTENSION_KEY] = chat.AnsweredQuestions()
    app.before_request(common.check_origin)
    app.before_request(common.check_access_token)
    app.teardown_appcontext(common.close_db)
    common.register_error_handlers(app)
    for module in (pages, sessions, render, correction, conversation, speech, chat, cancellation, transfer):
        app.register_blueprint(module.bp)
    return app
