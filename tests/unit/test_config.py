import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

from jl_teacher.config import PROJECT_ROOT, ConfigError, Settings, load_settings, settings_from_mapping
from jl_teacher.speech.services import SPEECH_SERVICES

NAMES = dotenv_values(PROJECT_ROOT / ".env.example").keys()


@pytest.fixture
def env_file(tmp_path, monkeypatch) -> Path:
    for name in [*NAMES, *(name for name in os.environ if name.startswith("GEMINI_"))]:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    return path


def test_sizes_in_bytes():
    settings = Settings(max_upload_mb=2, max_recording_mb=3)
    assert (settings.max_upload_bytes, settings.max_recording_bytes) == (2 * 1024 * 1024, 3 * 1024 * 1024)


def test_relative_path_belongs_to_the_project():
    assert settings_from_mapping({"DB_PATH": "other/x.db"}).db_path == PROJECT_ROOT / "other" / "x.db"


def test_trailing_slash_of_the_dictionary_is_removed():
    settings = settings_from_mapping({"JOTOBA_BASE_URL": "http://localhost:8080/"})
    assert settings.jotoba_base_url == "http://localhost:8080"


@pytest.mark.parametrize("address", ["http://localhost:8080/v1", "http://localhost:8080/v1/"])
def test_llm_url_ends_with_a_slash(address):
    settings = settings_from_mapping({"LLM_API_KEY": "key", "LLM_BASE_URL": address})
    assert settings.llm_base_url == "http://localhost:8080/v1/"


def test_values_from_env_file(env_file):
    env_file.write_text(
        "LLM_API_KEY=abc\nDB_PATH=/srv/kanji/x.db\nREASONING_EFFORT_CHAT=\nMAX_UPLOAD_MB=3\nLLM_MODEL_CHAT=m\n",
        encoding="utf-8",
    )
    settings = load_settings(env_file)
    assert settings.llm_api_key == "abc"
    assert settings.db_path == Path("/srv/kanji/x.db")
    assert settings.reasoning_effort_chat is None
    assert settings.max_upload_mb == 3
    assert settings.model_chat == "m"


def test_missing_api_key(env_file):
    assert load_settings(env_file) == Settings()


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("MAX_UPLOAD_MB", "ten", "integer"),
        ("CHAT_HISTORY_LIMIT", "0", "positive"),
        ("REASONING_EFFORT_RECOGNITION", "extreme", "REASONING_EFFORT_RECOGNITION"),
        ("JOTOBA_BASE_URL", "jotoba.de", "JOTOBA_BASE_URL"),
        ("SPEECH_BASE_URL", "example.com", "SPEECH_BASE_URL"),
        ("SPEECH_SERVICE", "whisper", "SPEECH_SERVICE"),
        ("LLM_BASE_URL", "generativelanguage.googleapis.com", "LLM_BASE_URL"),
        ("LLM_BASE_URL", "", "LLM_BASE_URL"),
        ("LLM_MODEL_RECOGNITION", "", "LLM_MODEL_RECOGNITION"),
        ("LLM_MODEL_CHAT", " ", "LLM_MODEL_CHAT"),
        ("LLM_MODEL_CORRECTION", "", "LLM_MODEL_CORRECTION"),
        ("LLM_MODEL_CONVERSATION", "", "LLM_MODEL_CONVERSATION"),
        ("DB_PATH", " ", "DB_PATH"),
        ("MAX_RECORDING_MB", "0", "positive"),
        ("DICTIONARY_MAX_KANJI", "-1", "positive"),
    ],
)
def test_invalid_values(env_file, monkeypatch, name, value, message):
    monkeypatch.setenv("LLM_API_KEY", "key")
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=message):
        load_settings(env_file)


def test_settings_from_mapping_ignores_the_environment(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_CHAT", "from-environment")
    cookie_value = "abc-123"
    settings = settings_from_mapping({"LLM_API_KEY": "key", "DB_PATH": "/data/app.db"}, access_token=cookie_value)
    assert settings.model_chat != "from-environment"
    assert settings.db_path == Path("/data/app.db")
    assert settings.access_token == cookie_value
    assert cookie_value not in repr(settings)


def test_no_access_token_from_env(env_file, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "key")
    assert load_settings(env_file).access_token is None


def test_api_key_is_not_in_the_representation():
    assert "key-value" not in repr(Settings(llm_api_key="key-value"))


def test_names_of_version_1_0_are_still_valid():
    settings = settings_from_mapping(
        {"GEMINI_API_KEY": "key", "GEMINI_BASE_URL": "http://localhost:8080/v1", "GEMINI_MODEL_CHAT": "m"}
    )
    assert (settings.llm_api_key, settings.speech_api_key) == ("key", "key")
    assert (settings.llm_base_url, settings.model_chat) == ("http://localhost:8080/v1/", "m")
    assert settings_from_mapping({"GEMINI_MODEL_CHAT": "old", "LLM_MODEL_CHAT": "new"}).model_chat == "new"
    with pytest.raises(ConfigError, match="GEMINI_MODEL_CHAT"):
        settings_from_mapping({"GEMINI_MODEL_CHAT": ""})


@pytest.mark.parametrize(
    ("values", "service"),
    [
        ({}, "gemini"),
        ({"LLM_BASE_URL": "https://api.openai.com/v1"}, "openai"),
        ({"LLM_BASE_URL": "https://api.anthropic.com/v1"}, "off"),
        ({"LLM_BASE_URL": "https://api.anthropic.com/v1", "GEMINI_API_KEY": "g"}, "gemini"),
        ({"LLM_BASE_URL": "https://api.anthropic.com/v1", "SPEECH_SERVICE": "openai"}, "openai"),
        ({"SPEECH_SERVICE": "off"}, "off"),
    ],
)
def test_speech_service(values, service):
    assert settings_from_mapping(values).speech_service == service


def test_values_for_speech():
    old = {"GEMINI_NATIVE_BASE_URL": "http://localhost:1/v1", "GEMINI_MODEL_TRANSCRIPTION": "old"}
    settings = settings_from_mapping(old)
    assert (settings.speech_base_url, settings.model_transcription) == ("http://localhost:1/v1/", "old")
    settings = settings_from_mapping({**old, "SPEECH_SERVICE": "openai", "SPEECH_API_KEY": "s"})
    preset = SPEECH_SERVICES["openai"]
    assert (settings.speech_base_url, settings.model_transcription) == (preset.base_url, preset.model)
    assert settings.speech_api_key == "s"
    settings = settings_from_mapping({**old, "SPEECH_BASE_URL": "http://localhost:2/v1", "SPEECH_MODEL": "new"})
    assert (settings.speech_base_url, settings.model_transcription) == ("http://localhost:2/v1/", "new")


@pytest.mark.parametrize(
    ("values", "llm_key", "speech_key"),
    [
        ({"LLM_API_KEY": "a"}, "a", "a"),
        ({"LLM_API_KEY": "", "GEMINI_API_KEY": "g"}, "g", "g"),
        ({"LLM_API_KEY": "a", "GEMINI_API_KEY": "g"}, "a", "g"),
        ({"LLM_API_KEY": "a", "LLM_BASE_URL": "https://example.com"}, "a", ""),
        ({"GEMINI_API_KEY": "g", "LLM_BASE_URL": "https://example.com"}, "", "g"),
        ({"LLM_API_KEY": "a", "GEMINI_API_KEY": "g", "LLM_BASE_URL": "https://example.com"}, "a", "g"),
        ({"LLM_API_KEY": "a", "GEMINI_API_KEY": "g", "SPEECH_SERVICE": "openai"}, "a", ""),
        ({"LLM_API_KEY": "a", "SPEECH_API_KEY": "s"}, "a", "s"),
    ],
)
def test_no_key_is_sent_to_another_provider(values, llm_key, speech_key):
    settings = settings_from_mapping(values)
    assert (settings.llm_api_key, settings.speech_api_key) == (llm_key, speech_key)
