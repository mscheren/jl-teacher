from pathlib import Path

import pytest
from dotenv import dotenv_values

from jl_teacher.config import PROJECT_ROOT, ConfigError, Settings, load_settings, settings_from_mapping

ENV_EXAMPLE = dotenv_values(PROJECT_ROOT / ".env.example")


@pytest.fixture
def env_file(tmp_path, monkeypatch) -> Path:
    for name in {*ENV_EXAMPLE, *OLD_NAMES}:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    return path


def test_defaults(env_file, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "key")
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


OLD_NAMES = {"GEMINI_API_KEY", "GEMINI_BASE_URL", "GEMINI_NATIVE_BASE_URL", "GEMINI_MODEL_TRANSCRIPTION"} | {
    f"GEMINI_{name[4:]}" for name in ENV_EXAMPLE if name.startswith("LLM_MODEL_")
}


def test_env_example_contains_all_settings_with_their_defaults():
    class Recorder(dict):
        names = set()

        def get(self, name, default=None):
            self.names.add(name)
            return super().get(name, default)

    settings = settings_from_mapping(Recorder({**ENV_EXAMPLE, "LLM_API_KEY": "key"}))
    assert settings == Settings("key", speech_api_key="key") == settings_from_mapping({"LLM_API_KEY": "key"})
    assert Recorder.names - OLD_NAMES == ENV_EXAMPLE.keys()


def test_jotoba_url_trailing_slash_is_removed(env_file, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "key")
    monkeypatch.setenv("JOTOBA_BASE_URL", "http://localhost:8080/")
    assert load_settings(env_file).jotoba_base_url == "http://localhost:8080"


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
    assert settings.model_chat == "gemini-3.5-flash-lite"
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
    assert (settings.speech_base_url, settings.model_transcription) == ("https://api.openai.com/v1/", "gpt-transcribe")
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
