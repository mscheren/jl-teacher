"""Settings from the environment (.env), validated at startup and combined with the ones from the UI."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, get_args

from dotenv import load_dotenv

from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.settings_store import Effort, LLMSettings, StoredSettings
from jl_teacher.urls import GEMINI_HOST, host

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_URL = f"https://{GEMINI_HOST}/v1beta/openai/"
DEFAULT_NATIVE_BASE_URL = f"https://{GEMINI_HOST}/v1beta"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TRANSCRIPTION_MODEL = "gemini-transcribe-1"
REASONING_EFFORTS: tuple[str, ...] = get_args(Effort)
DEFAULT_JOTOBA_URL = "https://jotoba.de"


class ConfigError(RuntimeError):
    """Raised when a setting is invalid."""


@dataclass(frozen=True)
class Settings:  # pylint: disable=too-many-instance-attributes  # one per setting
    """All runtime settings. Created by `settings_from_mapping()` or directly in tests."""

    llm_api_key: str = field(default="", repr=False)  # empty: every request to the model fails with a hint
    llm_base_url: str = DEFAULT_BASE_URL
    speech_api_key: str = field(default="", repr=False)  # for gemini_native_base_url
    gemini_native_base_url: str = DEFAULT_NATIVE_BASE_URL
    model_recognition: str = DEFAULT_MODEL
    model_chat: str = DEFAULT_MODEL
    model_correction: str = DEFAULT_MODEL
    model_conversation: str = DEFAULT_MODEL
    model_transcription: str = DEFAULT_TRANSCRIPTION_MODEL
    reasoning_effort_recognition: str | None = "medium"
    reasoning_effort_chat: str | None = "low"
    reasoning_effort_correction: str | None = "medium"
    reasoning_effort_conversation: str | None = "medium"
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


def _api_keys(values: Mapping[str, str], base_url: str, native_base_url: str) -> dict[str, str]:
    """The keys for the language model and for speech. GEMINI_API_KEY is never sent to another provider."""
    key, gemini_key = (values.get(name, "").strip() for name in ("LLM_API_KEY", "GEMINI_API_KEY"))
    old_url = values.get("GEMINI_BASE_URL", DEFAULT_BASE_URL)
    is_gemini = host(base_url) in (host(old_url), host(native_base_url))
    return {
        "llm_api_key": key or (gemini_key if is_gemini else ""),
        "speech_api_key": gemini_key or (key if host(base_url) == host(native_base_url) else ""),
    }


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
    native_base_url = _url(values, "GEMINI_NATIVE_BASE_URL", DEFAULT_NATIVE_BASE_URL)
    return Settings(
        **_api_keys(values, base_url, native_base_url),
        llm_base_url=base_url,
        gemini_native_base_url=native_base_url,
        model_recognition=_text(values, _llm_name(values, "MODEL_RECOGNITION"), DEFAULT_MODEL),
        model_chat=_text(values, _llm_name(values, "MODEL_CHAT"), DEFAULT_MODEL),
        model_correction=_text(values, _llm_name(values, "MODEL_CORRECTION"), DEFAULT_MODEL),
        model_conversation=_text(values, _llm_name(values, "MODEL_CONVERSATION"), DEFAULT_MODEL),
        model_transcription=_text(values, "GEMINI_MODEL_TRANSCRIPTION", DEFAULT_TRANSCRIPTION_MODEL),
        reasoning_effort_recognition=_effort(values, "REASONING_EFFORT_RECOGNITION", "medium"),
        reasoning_effort_chat=_effort(values, "REASONING_EFFORT_CHAT", "low"),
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


def merge_stored(settings: Settings, stored: StoredSettings, secrets: SecretStore) -> Settings:
    """Replace the values that are set in the UI. The others keep the value from .env or the default.

    Raises:
        StoreError: If the secrets cannot be read.
    """
    changes: dict[str, Any] = {}
    if api_key := secrets.get(llm_key_name(settings.llm_base_url)):
        changes["llm_api_key"] = api_key
        if host(settings.llm_base_url) == host(settings.gemini_native_base_url):
            changes["speech_api_key"] = api_key
    llm = stored.llm or LLMSettings()
    for name, function in llm.functions().items():
        if model := function.model or llm.model:
            changes[f"model_{name}"] = model
        if function.effort is not None:
            changes[f"reasoning_effort_{name}"] = function.effort or None
    return replace(settings, **changes)
