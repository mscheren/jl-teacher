from pathlib import Path

import pytest
from dotenv import dotenv_values

from jl_teacher.config import PROJECT_ROOT, ConfigError, Settings, load_settings, settings_from_mapping

ENV_EXAMPLE = dotenv_values(PROJECT_ROOT / ".env.example")


@pytest.fixture
def env_file(tmp_path, monkeypatch) -> Path:
    for name in ENV_EXAMPLE:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    return path


def test_defaults(env_file, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    settings = load_settings(env_file)
    assert settings.model_recognition == "gemini-3.5-flash-lite"
    assert settings.reasoning_effort_recognition == "medium"
    assert (settings.model_correction, settings.reasoning_effort_correction) == ("gemini-3.5-flash-lite", "medium")
    assert (settings.model_conversation, settings.reasoning_effort_conversation) == ("gemini-3.5-flash-lite", "medium")
    assert settings.conversation_history_limit == 40
    assert settings.model_transcription == "gemini-transcribe-1"
    assert settings.max_recording_bytes == 5 * 1024 * 1024
    assert settings.db_path == PROJECT_ROOT / "data" / "app.db"
    assert settings.max_upload_bytes == 10 * 1024 * 1024
    assert settings.jotoba_base_url == "https://jotoba.de"
    assert (settings.dictionary_timeout_seconds, settings.dictionary_max_kanji) == (10, 100)


def test_env_example_contains_all_settings_with_their_defaults():
    class Recorder(dict):
        names = set()

        def get(self, name, default=None):
            self.names.add(name)
            return super().get(name, default)

    settings = settings_from_mapping(Recorder({**ENV_EXAMPLE, "GEMINI_API_KEY": "key"}))
    assert settings == Settings("key") == settings_from_mapping({"GEMINI_API_KEY": "key"})
    assert Recorder.names == ENV_EXAMPLE.keys()


def test_jotoba_url_trailing_slash_is_removed(env_file, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    monkeypatch.setenv("JOTOBA_BASE_URL", "http://localhost:8080/")
    assert load_settings(env_file).jotoba_base_url == "http://localhost:8080"


@pytest.mark.parametrize("address", ["http://localhost:8080/v1", "http://localhost:8080/v1/"])
def test_gemini_url_ends_with_a_slash(address):
    settings = settings_from_mapping({"GEMINI_API_KEY": "key", "GEMINI_BASE_URL": address})
    assert settings.gemini_base_url == "http://localhost:8080/v1/"


def test_values_from_env_file(env_file):
    env_file.write_text(
        "GEMINI_API_KEY=abc\nDB_PATH=/srv/kanji/x.db\nREASONING_EFFORT_CHAT=\nMAX_UPLOAD_MB=3\nGEMINI_MODEL_CHAT=m\n",
        encoding="utf-8",
    )
    settings = load_settings(env_file)
    assert settings.gemini_api_key == "abc"
    assert settings.db_path == Path("/srv/kanji/x.db")
    assert settings.reasoning_effort_chat is None
    assert settings.max_upload_mb == 3
    assert settings.model_chat == "m"


def test_missing_api_key(env_file):
    with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
        load_settings(env_file)


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("MAX_UPLOAD_MB", "ten", "integer"),
        ("CHAT_HISTORY_LIMIT", "0", "positive"),
        ("REASONING_EFFORT_RECOGNITION", "extreme", "REASONING_EFFORT_RECOGNITION"),
        ("JOTOBA_BASE_URL", "jotoba.de", "JOTOBA_BASE_URL"),
        ("GEMINI_NATIVE_BASE_URL", "", "GEMINI_NATIVE_BASE_URL"),
        ("GEMINI_BASE_URL", "generativelanguage.googleapis.com", "GEMINI_BASE_URL"),
        ("GEMINI_BASE_URL", "", "GEMINI_BASE_URL"),
        ("GEMINI_MODEL_RECOGNITION", "", "GEMINI_MODEL_RECOGNITION"),
        ("GEMINI_MODEL_CHAT", " ", "GEMINI_MODEL_CHAT"),
        ("GEMINI_MODEL_CORRECTION", "", "GEMINI_MODEL_CORRECTION"),
        ("GEMINI_MODEL_CONVERSATION", "", "GEMINI_MODEL_CONVERSATION"),
        ("GEMINI_MODEL_TRANSCRIPTION", "", "GEMINI_MODEL_TRANSCRIPTION"),
        ("DB_PATH", " ", "DB_PATH"),
        ("MAX_RECORDING_MB", "0", "positive"),
        ("DICTIONARY_MAX_KANJI", "-1", "positive"),
    ],
)
def test_invalid_values(env_file, monkeypatch, name, value, message):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=message):
        load_settings(env_file)


def test_settings_from_mapping_ignores_the_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL_CHAT", "from-environment")
    cookie_value = "abc-123"
    settings = settings_from_mapping({"GEMINI_API_KEY": "key", "DB_PATH": "/data/app.db"}, access_token=cookie_value)
    assert settings.model_chat == "gemini-3.5-flash-lite"
    assert settings.db_path == Path("/data/app.db")
    assert settings.access_token == cookie_value
    assert cookie_value not in repr(settings)


def test_no_access_token_from_env(env_file, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    assert load_settings(env_file).access_token is None


def test_api_key_is_not_in_the_representation():
    assert "key-value" not in repr(Settings(gemini_api_key="key-value"))
