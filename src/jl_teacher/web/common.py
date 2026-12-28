"""Access to the services of the app for the blueprints: DB connection, settings, clients."""

import sqlite3
from typing import cast

from flask import Flask, current_app, g

from jl_teacher.alerts import Alerts
from jl_teacher.config import Settings
from jl_teacher.db import connect
from jl_teacher.dictionary.client import Dictionary
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.capabilities import CapabilityMemory
from jl_teacher.runtime import Runtime, RuntimeHolder
from jl_teacher.services.settings import SettingsService
from jl_teacher.speech.synthesis import SpeechSynthesizer
from jl_teacher.speech.transcription import Transcriber
from jl_teacher.web.cancellation import CancellableLLM

RUNTIME_KEY = "jl_runtime"
SETTINGS_KEY = "jl_settings"
ALERTS_KEY = "jl_alerts"
SYNTHESIZER_KEY = "jl_synthesizer"
CAPABILITIES_KEY = "jl_capabilities"


def runtime_holder(app: Flask) -> RuntimeHolder:
    """The runtime of an app, also for use outside of a request.

    Args:
        app: The app.

    Returns:
        The holder of the current runtime.
    """
    return cast(RuntimeHolder, app.extensions[RUNTIME_KEY])


def alerts() -> Alerts | None:
    """The alarms and notifications.

    Returns:
        The service, None if the platform has none.
    """
    return cast(Alerts | None, current_app.extensions.get(ALERTS_KEY))


def apply_settings() -> None:
    """Use the changed settings for the alarms, and from the next request on."""
    runtime_holder(current_app).replace()
    if service := alerts():
        service.plan()


def settings_service() -> SettingsService:
    """Access to the settings from the UI.

    Returns:
        The service of the current app.
    """
    return cast(SettingsService, current_app.extensions[SETTINGS_KEY])


def capability_memory() -> CapabilityMemory:
    """What the models accept, shared by all LLM clients.

    Returns:
        The memory of the current app.
    """
    return cast(CapabilityMemory, current_app.extensions[CAPABILITIES_KEY])


def _runtime() -> Runtime:
    """The runtime from the start of the current request."""
    if "runtime" not in g:
        g.runtime = runtime_holder(current_app).current()
    return cast(Runtime, g.runtime)


def settings() -> Settings:
    """The settings that apply to the current request.

    Returns:
        The settings.
    """
    return _runtime().settings


def assistant() -> Assistant:
    """The model with the settings of the app.

    Returns:
        An assistant that sends nothing more after the current request was cancelled.
    """
    runtime = _runtime()
    return Assistant(CancellableLLM(runtime.llm), runtime.settings)


def dictionary() -> Dictionary:
    """The dictionary of the app.

    Returns:
        The client.
    """
    return _runtime().dictionary


def synthesizer() -> SpeechSynthesizer:
    """The text to speech service of the app.

    Returns:
        The client.
    """
    return cast(SpeechSynthesizer, current_app.extensions[SYNTHESIZER_KEY])


def transcriber() -> Transcriber | None:
    """The speech to text service of the app.

    Returns:
        The client, None if speech to text is switched off.
    """
    return _runtime().transcriber


def db() -> sqlite3.Connection:
    """The database connection of the current request, opened on first use.

    Returns:
        The connection, which is closed after the request.
    """
    if "db" not in g:
        g.db = connect(settings().db_path)
    return cast(sqlite3.Connection, g.db)


def close_db(_exc: BaseException | None = None) -> None:
    """Close the request's connection, if one was opened."""
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()
