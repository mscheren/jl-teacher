"""Settings from the environment (.env), validated at startup. See settings_merge.py for the ones from the UI."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from importlib.metadata import version
from pathlib import Path
from typing import Any, NamedTuple, get_args

from dotenv import load_dotenv

from jl_teacher.catalogue import DEFAULT_LANGUAGE
from jl_teacher.levels import DEFAULT_LEVEL, PROFILES, Level, LevelProfile
from jl_teacher.llm.providers import PROVIDERS, ProviderId, provider_of
from jl_teacher.settings_store import (
    MODEL_FUNCTIONS,
    Effort,
    FocusSettings,
    LearnerSettings,
    ModelFunction,
    ReminderSettings,
)
from jl_teacher.speech.services import SPEECH_SERVICES, SpeechChoice, default_choice
from jl_teacher.storage.connection import Connection, StorageType
from jl_teacher.urls import host

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_URL = PROVIDERS["gemini"].base_url
DEFAULT_MODEL = PROVIDERS["gemini"].model
REASONING_EFFORTS: tuple[str, ...] = get_args(Effort)
SPEECH_CHOICES: tuple[str, ...] = get_args(SpeechChoice)
DEFAULT_JOTOBA_URL = "https://jotoba.de"


LIMITS = (
    "max_upload_mb",
    "max_recording_mb",
    "chat_history_limit",
    "conversation_history_limit",
    "dictionary_timeout_seconds",
    "dictionary_max_kanji",
)
DEFAULT_EFFORTS: Mapping[ModelFunction, Effort] = {
    "recognition": "medium",
    "chat": "low",
    "correction": "medium",
    "conversation": "medium",
    "focus": "low",
}


class ConfigError(RuntimeError):
    """Raised when a setting is invalid."""


class ModelOptions(NamedTuple):
    """What a function sends to the provider."""

    model: str
    effort: str | None  # None: the parameter for the reasoning effort is not sent


def default_models(model: str) -> dict[ModelFunction, ModelOptions]:
    """The options without any settings.

    Args:
        model: The model of all functions.

    Returns:
        The options by function.
    """
    return {name: ModelOptions(model, DEFAULT_EFFORTS[name]) for name in MODEL_FUNCTIONS}


@dataclass(frozen=True)
class Settings:  # pylint: disable=too-many-instance-attributes  # one per setting
    """All runtime settings. Created by `settings_from_mapping()` or directly in tests."""

    llm_api_key: str = field(default="", repr=False)  # empty: every request to the model fails with a hint
    llm_provider: ProviderId = "gemini"
    llm_base_url: str = DEFAULT_BASE_URL
    speech_service: SpeechChoice = "gemini"
    speech_api_key: str = field(default="", repr=False)
    speech_base_url: str = SPEECH_SERVICES["gemini"].base_url
    models: Mapping[ModelFunction, ModelOptions] = field(default_factory=lambda: default_models(DEFAULT_MODEL))
    model_transcription: str = SPEECH_SERVICES["gemini"].model
    learner: LearnerSettings = field(default=LearnerSettings(), repr=False)
    focus: FocusSettings = FocusSettings()
    reminders: ReminderSettings = ReminderSettings()
    has_alerts: bool = False  # the platform shows notifications while the app is closed
    storage: Connection | None = None
    storage_types: tuple[StorageType, ...] = ("folder", "google_drive", "webdav")  # the ones that the platform supports
    language: str = DEFAULT_LANGUAGE  # of the interface, see catalogue.py
    level: Level | None = None  # None: the learner has not chosen one yet
    version: str = ""  # of the installed app, only shown
    db_path: Path = PROJECT_ROOT / "data" / "app.db"
    max_upload_mb: int = 10
    max_recording_mb: int = 5
    chat_history_limit: int = 20
    conversation_history_limit: int = 40
    jotoba_base_url: str = DEFAULT_JOTOBA_URL
    dictionary_timeout_seconds: int = 10
    dictionary_max_kanji: int = 100  # per render; Kanji beyond this keep the model's data (Jotoba fair use)
    access_token: str | None = field(default=None, repr=False)  # if set, every request must carry it as a cookie

    @property
    def profile(self) -> LevelProfile:
        """How the app teaches at the level of the learner."""
        return PROFILES[self.level or DEFAULT_LEVEL]

    @property
    def max_upload_bytes(self) -> int:
        """Maximum size of a single uploaded image in bytes."""
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_recording_bytes(self) -> int:
        """Maximum size of a voice recording in bytes."""
        return self.max_recording_mb * 1024 * 1024


def _text(values: Mapping[str, str], name: str, default: str) -> str:
    value = values.get(name, default).strip()
    if not value:
        raise ConfigError(f"{name} must not be empty")
    return value


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _effort(values: Mapping[str, str], name: str, default: str) -> str | None:
    value = values.get(name, default).strip()
    if value and value not in REASONING_EFFORTS:
        raise ConfigError(f"{name} must be empty or one of {REASONING_EFFORTS}, got '{value}'")
    return value or None


def _url(values: Mapping[str, str], name: str, default: str) -> str:
    value = values.get(name, default).strip().rstrip("/")
    if not value.startswith(("https://", "http://")):
        raise ConfigError(f"{name} must be an http(s) URL, got '{value}'")
    return value


def _positive_int(values: Mapping[str, str], name: str, default: int) -> int:
    raw = values.get(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got '{raw}'") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be positive, got {value}")
    return value


def _limits(values: Mapping[str, str]) -> dict[str, Any]:
    return {name: _positive_int(values, name.upper(), getattr(Settings, name)) for name in LIMITS}


def _speech(values: Mapping[str, str], base_url: str) -> dict[str, Any]:
    """The settings for speech to text. By default the service that fits the provider."""
    service: Any = values.get("SPEECH_SERVICE", "").strip()
    if service not in ("", *SPEECH_CHOICES):
        raise ConfigError(f"SPEECH_SERVICE must be empty or one of {SPEECH_CHOICES}, got '{service}'")
    service = service or default_choice(provider_of(base_url))
    if service == "off":
        return {"speech_service": service}
    preset = SPEECH_SERVICES[service]
    # An empty value means the default, because it depends on the service.
    speech_url = values.get("SPEECH_BASE_URL", "").strip() or preset.base_url
    speech_url = _url({"SPEECH_BASE_URL": speech_url}, "SPEECH_BASE_URL", "") + "/"
    key = values.get("SPEECH_API_KEY", "").strip()
    if not key and host(base_url) == host(speech_url):
        key = values.get("LLM_API_KEY", "").strip()
    return {
        "speech_service": service,
        "speech_api_key": key,
        "speech_base_url": speech_url,
        "model_transcription": values.get("SPEECH_MODEL", "").strip() or preset.model,
    }


def load_settings(env_file: Path | None = None) -> Settings:
    """Load settings from the environment and the .env file.

    Args:
        env_file: Optional path to a .env file; defaults to `<project root>/.env`.

    Returns:
        The validated settings.

    Raises:
        ConfigError: If a value is invalid. The message names the variable.
    """
    load_dotenv(env_file or PROJECT_ROOT / ".env")
    return replace(settings_from_mapping(os.environ), version=version("jl-teacher"))


def settings_from_mapping(values: Mapping[str, str], access_token: str | None = None) -> Settings:
    """Validate raw values (keys as in .env.example) and build the settings.

    Args:
        values: Setting names and values; missing names get their default.
        access_token: Cookie value required on every request, see `Settings.access_token`.

    Returns:
        The validated settings.

    Raises:
        ConfigError: See `load_settings`.
    """
    base_url = _url(values, "LLM_BASE_URL", DEFAULT_BASE_URL) + "/"
    provider = provider_of(base_url)
    default_model = PROVIDERS[provider].model or DEFAULT_MODEL
    models: dict[ModelFunction, ModelOptions] = {
        name: ModelOptions(
            _text(values, f"LLM_MODEL_{name.upper()}", default_model),
            _effort(values, f"REASONING_EFFORT_{name.upper()}", DEFAULT_EFFORTS[name]),
        )
        for name in MODEL_FUNCTIONS
        if name != "focus"
    }
    models["focus"] = models["chat"]  # the learning focus has no variables of its own
    return Settings(
        **_speech(values, base_url),
        **_limits(values),
        llm_api_key=values.get("LLM_API_KEY", "").strip(),
        llm_provider=provider,
        llm_base_url=base_url,
        models=models,
        db_path=_path(_text(values, "DB_PATH", str(Settings.db_path))),
        jotoba_base_url=_url(values, "JOTOBA_BASE_URL", Settings.jotoba_base_url),
        access_token=access_token,
    )
