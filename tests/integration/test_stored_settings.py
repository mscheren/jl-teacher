"""The app combines the settings from the UI with the ones from .env."""

from dataclasses import replace

import pytest

from jl_teacher import create_app
from jl_teacher.config import DEFAULT_BASE_URL
from jl_teacher.secret_store import FileSecretStore, llm_key_name
from jl_teacher.settings_store import FunctionSettings, LLMSettings, SettingsStore, StoredSettings
from jl_teacher.web.common import RUNTIME_KEY

KEY_NAME = llm_key_name(DEFAULT_BASE_URL)
STORED = StoredSettings(
    llm=LLMSettings(
        recognition=FunctionSettings(model="m1", effort="low"),
        chat=FunctionSettings(model="m2"),
        correction=FunctionSettings(effort=""),
        conversation=FunctionSettings(model="m3", effort="high"),
    )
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
        reasoning_effort_correction=None,
        model_conversation="m3",
        reasoning_effort_conversation="high",
    )


def test_model_for_all_functions(settings, folder):
    chat = FunctionSettings(model="other")
    SettingsStore(folder).save(StoredSettings(llm=LLMSettings(model="all", chat=chat)))
    result = used(replace(settings, model_correction="from-env"))
    assert (result.model_recognition, result.model_correction, result.model_conversation) == ("all", "all", "all")
    assert result.model_chat == "other"


def test_stored_key_is_not_sent_to_another_host(settings, folder):
    FileSecretStore(folder).set(KEY_NAME, "stored-key")
    assert used(replace(settings, gemini_native_base_url="https://example.com")).speech_api_key == "test-key"
    assert used(replace(settings, llm_base_url="https://example.com/v1/")).llm_api_key == "test-key"
    same_host = DEFAULT_BASE_URL.replace("v1beta", "v1")
    assert used(replace(settings, llm_base_url=same_host)).llm_api_key == "stored-key"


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
