"""The app combines the settings from the UI with the ones from .env."""

from dataclasses import replace

import pytest

from jl_teacher import create_app
from jl_teacher.config import DEFAULT_BASE_URL
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.secret_store import FileSecretStore, llm_key_name
from jl_teacher.settings_store import (
    FunctionSettings,
    LLMSettings,
    SettingsStore,
    SpeechServiceSettings,
    SpeechSettings,
    StoredSettings,
)
from jl_teacher.web.common import RUNTIME_KEY

KEY_NAME = llm_key_name(DEFAULT_BASE_URL)
STORED = StoredSettings(
    providers={
        "gemini": LLMSettings(
            recognition=FunctionSettings(model="m1", effort="low"),
            chat=FunctionSettings(model="m2"),
            correction=FunctionSettings(effort=""),
            conversation=FunctionSettings(model="m3", effort="high"),
        )
    }
)


@pytest.fixture
def folder(settings):
    return settings.db_path.parent


def used(settings):
    return create_app(settings).extensions[RUNTIME_KEY].current().settings


def test_without_stored_values_nothing_changes(settings, folder):
    assert used(settings) == settings
    assert not list(folder.glob("*.json"))


def test_stored_values_take_precedence(settings, folder):
    SettingsStore(folder).save(STORED)
    FileSecretStore(folder).set(KEY_NAME, "stored-key")
    assert used(settings) == replace(
        settings,
        llm_api_key="stored-key",
        speech_api_key="stored-key",
        model_recognition="m1",
        reasoning_effort_recognition="low",
        model_chat="m2",
        model_focus="m2",
        reasoning_effort_correction=None,
        model_conversation="m3",
        reasoning_effort_conversation="high",
    )


def test_model_for_all_functions(settings, folder):
    chat = FunctionSettings(model="other")
    SettingsStore(folder).save(StoredSettings(providers={"gemini": LLMSettings(model="all", chat=chat)}))
    result = used(replace(settings, model_correction="from-env"))
    assert (result.model_recognition, result.model_correction, result.model_conversation) == ("all", "all", "all")
    assert result.model_chat == "other"


def test_stored_key_is_not_sent_to_another_host(settings, folder):
    FileSecretStore(folder).set(KEY_NAME, "stored-key")
    assert used(replace(settings, speech_base_url="https://example.com/")).speech_api_key == "test-key"
    assert used(replace(settings, llm_base_url="https://example.com/v1/")).llm_api_key == "test-key"
    same_host = DEFAULT_BASE_URL.replace("v1beta", "v1")
    assert used(replace(settings, llm_base_url=same_host)).llm_api_key == "stored-key"


def test_other_provider_gets_its_preset_and_nothing_from_env(settings, folder):
    env = replace(settings, model_chat="from-env", reasoning_effort_chat=None)
    SettingsStore(folder).save(StoredSettings(provider="openai"))
    result = used(env)
    assert (result.llm_provider, result.llm_base_url) == ("openai", "https://api.openai.com/v1/")
    assert (result.llm_api_key, result.speech_service, result.speech_api_key) == ("", "openai", "")
    assert result.model_chat == result.model_recognition == PROVIDERS["openai"].model
    assert result.reasoning_effort_chat == "low"


def test_speech_service_is_independent_of_the_provider(settings, folder):
    services = {"gemini": SpeechServiceSettings(model="m")}
    stored = StoredSettings(provider="anthropic", speech=SpeechSettings(service="gemini", services=services))
    SettingsStore(folder).save(stored)
    result = used(settings)
    assert (result.speech_service, result.speech_api_key, result.model_transcription) == ("gemini", "test-key", "m")
    SettingsStore(folder).save(StoredSettings(provider="anthropic"))
    assert (used(settings).speech_service, used(settings).speech_api_key) == ("off", "")


def test_key_from_env_is_not_sent_to_an_address_from_the_ui(settings, folder):
    llm = LLMSettings(base_url="https://proxy.example.com/v1")
    SettingsStore(folder).save(StoredSettings(providers={"gemini": llm}))
    assert (used(settings).llm_base_url, used(settings).llm_api_key) == ("https://proxy.example.com/v1/", "")


@pytest.mark.parametrize("name", ["settings.json", "secrets.json"])
def test_unusable_file_is_reported_and_ignored(settings, folder, caplog, name):
    SettingsStore(folder).save(STORED)
    FileSecretStore(folder).set(KEY_NAME, "stored-key")
    (folder / name).write_text("{", encoding="utf-8")
    assert used(settings) == settings
    assert name in caplog.text
    assert "stored-key" not in caplog.text


def test_export_contains_no_stored_key(settings, folder):
    FileSecretStore(folder).set(KEY_NAME, "stored-key")
    export = create_app(settings).test_client().get("/api/export")
    assert export.status_code == 200
    assert b"stored-key" not in export.data
