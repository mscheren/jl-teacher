"""Settings from the environment (.env), validated at startup. See settings_merge.py for the ones from the UI."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, get_args

from dotenv import load_dotenv

from jl_teacher.llm.providers import PROVIDERS, ProviderId, provider_of
from jl_teacher.settings_store import Effort, FocusSettings, ReminderSettings
from jl_teacher.speech.services import SPEECH_SERVICES, SpeechChoice, default_choice
from jl_teacher.storage.connection import Connection, StorageType
from jl_teacher.urls import GEMINI_HOST, host

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_URL = PROVIDERS["gemini"].base_url
DEFAULT_MODEL = PROVIDERS["gemini"].model
REASONING_EFFORTS: tuple[str, ...] = get_args(Effort)
SPEECH_CHOICES: tuple[str, ...] = get_args(SpeechChoice)
DEFAULT_JOTOBA_URL = "https://jotoba.de"


class ConfigError(RuntimeError):
    """Raised when a setting is invalid."""


@dataclass(frozen=True)
class Settings:  # pylint: disable=too-many-instance-attributes  # one per setting
    """All runtime settings. Created by `settings_from_mapping()` or directly in tests."""

    llm_api_key: str = field(default="", repr=False)  # empty: every request to the model fails with a hint
    llm_provider: ProviderId = "gemini"
    llm_base_url: str = DEFAULT_BASE_URL
    speech_service: SpeechChoice = "gemini"
    speech_api_key: str = field(default="", repr=False)
    speech_base_url: str = SPEECH_SERVICES["gemini"].base_url
    model_recognition: str = DEFAULT_MODEL
    model_chat: str = DEFAULT_MODEL
    model_correction: str = DEFAULT_MODEL
    model_conversation: str = DEFAULT_MODEL
    model_focus: str = DEFAULT_MODEL
    model_transcription: str = SPEECH_SERVICES["gemini"].model
    reasoning_effort_recognition: str | None = "medium"
    reasoning_effort_chat: str | None = "low"
    reasoning_effort_correction: str | None = "medium"
    reasoning_effort_conversation: str | None = "medium"
    reasoning_effort_focus: str | None = "low"
    focus: FocusSettings = FocusSettings()
    reminders: ReminderSettings = ReminderSettings()
    has_alerts: bool = False  # the platform shows notifications while the app is closed
    storage: Connection | None = None
    storage_types: tuple[StorageType, ...] = ("folder", "google_drive", "webdav")  # the ones that the platform supports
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


def _positive_int(values: Mapping[str, str], name: str, default: str) -> int:
    raw = values.get(name, default).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got '{raw}'") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be positive, got {value}")
    return value


def _llm_name(values: Mapping[str, str], name: str) -> str:
    """The name of a value for the language model: `LLM_<name>`, or the older `GEMINI_<name>` if only this is set."""
    old = f"GEMINI_{name}"
    return old if old in values and f"LLM_{name}" not in values else f"LLM_{name}"


def _speech(values: Mapping[str, str], base_url: str) -> dict[str, Any]:
    """The settings for speech to text. By default the service that fits the provider, or Gemini if its key is set."""
    gemini_key = values.get("GEMINI_API_KEY", "").strip()
    service: Any = values.get("SPEECH_SERVICE", "").strip()
    if service not in ("", *SPEECH_CHOICES):
        raise ConfigError(f"SPEECH_SERVICE must be empty or one of {SPEECH_CHOICES}, got '{service}'")
    service = service or ("gemini" if gemini_key else default_choice(provider_of(base_url)))
    if service == "off":
        return {"speech_service": service}
    preset = SPEECH_SERVICES[service]
    # names of version 1.0, only for Gemini. An empty value means the default, because it depends on the service.
    old = {"BASE_URL": "GEMINI_NATIVE_BASE_URL", "MODEL": "GEMINI_MODEL_TRANSCRIPTION", "API_KEY": "GEMINI_API_KEY"}

    def value(name: str) -> str:
        return values.get(f"SPEECH_{name}", "").strip() or (values.get(old[name], "").strip() if is_gemini else "")

    is_gemini = service == "gemini"
    speech_url = _url({"SPEECH_BASE_URL": value("BASE_URL") or preset.base_url}, "SPEECH_BASE_URL", "") + "/"
    key = value("API_KEY")
    if not key and host(base_url) == host(speech_url):
        key = values.get("LLM_API_KEY", "").strip()
    return {
        "speech_service": service,
        "speech_api_key": key,
        "speech_base_url": speech_url,
        "model_transcription": value("MODEL") or preset.model,
    }


def _llm_key(values: Mapping[str, str], base_url: str) -> str:
    """LLM_API_KEY, or GEMINI_API_KEY if the address is the one of Gemini or from version 1.0."""
    if key := values.get("LLM_API_KEY", "").strip():
        return key
    is_gemini = host(base_url) in (GEMINI_HOST, host(values.get("GEMINI_BASE_URL", DEFAULT_BASE_URL)))
    return values.get("GEMINI_API_KEY", "").strip() if is_gemini else ""


def load_settings(env_file: Path | None = None) -> Settings:
    """Load settings from the environment and the .env file.

    Args:
        env_file: Optional path to a .env file; defaults to `<project root>/.env`.

    Raises:
        ConfigError: If a value is invalid. The message names the variable.
    """
    load_dotenv(env_file or PROJECT_ROOT / ".env")
    return settings_from_mapping(os.environ)


def settings_from_mapping(values: Mapping[str, str], access_token: str | None = None) -> Settings:
    """Validate raw values (keys as in .env.example) and build the settings.

    Args:
        values: Setting names and values; missing names get their default.
        access_token: Cookie value required on every request, see `Settings.access_token`.

    Raises:
        ConfigError: See `load_settings`.
    """
    base_url = _url(values, _llm_name(values, "BASE_URL"), DEFAULT_BASE_URL) + "/"
    provider = provider_of(base_url)
    default_model = PROVIDERS[provider].model or DEFAULT_MODEL
    model_chat = _text(values, _llm_name(values, "MODEL_CHAT"), default_model)
    effort_chat = _effort(values, "REASONING_EFFORT_CHAT", "low")
    return Settings(
        **_speech(values, base_url),
        llm_api_key=_llm_key(values, base_url),
        llm_provider=provider,
        llm_base_url=base_url,
        model_recognition=_text(values, _llm_name(values, "MODEL_RECOGNITION"), default_model),
        model_chat=model_chat,
        model_focus=model_chat,
        model_correction=_text(values, _llm_name(values, "MODEL_CORRECTION"), default_model),
        model_conversation=_text(values, _llm_name(values, "MODEL_CONVERSATION"), default_model),
        reasoning_effort_recognition=_effort(values, "REASONING_EFFORT_RECOGNITION", "medium"),
        reasoning_effort_chat=effort_chat,
        reasoning_effort_focus=effort_chat,
        reasoning_effort_correction=_effort(values, "REASONING_EFFORT_CORRECTION", "medium"),
        reasoning_effort_conversation=_effort(values, "REASONING_EFFORT_CONVERSATION", "medium"),
        db_path=_path(_text(values, "DB_PATH", "data/app.db")),
        max_upload_mb=_positive_int(values, "MAX_UPLOAD_MB", "10"),
        max_recording_mb=_positive_int(values, "MAX_RECORDING_MB", "5"),
        chat_history_limit=_positive_int(values, "CHAT_HISTORY_LIMIT", "20"),
        conversation_history_limit=_positive_int(values, "CONVERSATION_HISTORY_LIMIT", "40"),
        jotoba_base_url=_url(values, "JOTOBA_BASE_URL", DEFAULT_JOTOBA_URL),
        dictionary_timeout_seconds=_positive_int(values, "DICTIONARY_TIMEOUT_SECONDS", "10"),
        dictionary_max_kanji=_positive_int(values, "DICTIONARY_MAX_KANJI", "100"),
        access_token=access_token,
    )
