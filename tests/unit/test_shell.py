import pytest

from jl_teacher.config import DEFAULT_BASE_URL
from jl_teacher.files import StoreError
from jl_teacher.secret_store import llm_key_name
from jl_teacher.settings_store import FunctionSettings, LLMSettings, SettingsStore, StoredSettings
from jl_teacher.shell import ShellSecretStore, take_over_settings
from tests.fakes import FakeShell

KEY_NAME = llm_key_name(DEFAULT_BASE_URL)
OFF = FunctionSettings(effort="")


@pytest.fixture
def store(tmp_path) -> SettingsStore:
    return SettingsStore(tmp_path)


def _take_over(shell: FakeShell, store: SettingsStore) -> LLMSettings | None:
    take_over_settings(shell, store, ShellSecretStore(shell.vault))
    return store.load().providers.get("gemini")


@pytest.mark.parametrize(
    ("model", "effort", "expected"),
    [
        ("", "medium", None),
        ("m", "medium", LLMSettings(model="m")),
        ("", "high", LLMSettings(recognition=FunctionSettings(effort="high"))),
        ("m", "off", LLMSettings(model="m", recognition=OFF, chat=OFF, correction=OFF, conversation=OFF, focus=OFF)),
        ("", "unknown", None),
    ],
)
def test_old_settings_are_moved(store, model, effort, expected):
    shell = FakeShell(api_key="old-key", model=model, effort=effort)
    assert _take_over(shell, store) == expected
    assert shell.vault.values == {KEY_NAME: "old-key"}


def test_nothing_to_move(store):
    shell = FakeShell()
    assert _take_over(shell, store) is None
    assert not store.path.exists()


def test_newer_values_are_kept(store):
    """The deletion of the old values failed at the last start, then the user changed the settings."""
    store.save(StoredSettings(providers={"gemini": LLMSettings(model="new")}))
    shell = FakeShell(api_key="old-key", model="old")
    shell.vault.values[KEY_NAME] = "new-key"
    assert _take_over(shell, store) == LLMSettings(model="new")
    assert shell.vault.values == {KEY_NAME: "new-key"}


def test_old_values_stay_if_the_settings_cannot_be_written(store, caplog):
    store.path.write_text("{", encoding="utf-8")
    shell = FakeShell(api_key="old-key", model="m", effort="high")
    take_over_settings(shell, store, ShellSecretStore(shell.vault))
    assert {"api_key", "model", "effort"} <= shell.vault.values.keys()
    assert "could not be taken over" in caplog.text
    assert "old-key" not in caplog.text


def test_old_values_stay_if_they_are_not_valid(store):
    shell = FakeShell(api_key="old-key", model="m" * 201)
    assert _take_over(shell, store) is None
    assert shell.vault.values["api_key"] == "old-key"


def test_lost_write_is_noticed(store, monkeypatch):
    shell = FakeShell(api_key="old-key")
    monkeypatch.setattr(shell.vault, "set", lambda _name, _value: None)
    _take_over(shell, store)
    assert shell.vault.values == {"api_key": "old-key"}


def test_key_that_cannot_be_decrypted_stays(store, monkeypatch):
    shell = FakeShell(api_key="encrypted", model="m")
    monkeypatch.setattr(shell.vault, "get", lambda _name: None)
    assert _take_over(shell, store) == LLMSettings(model="m")
    assert shell.vault.values == {"api_key": "encrypted"}


def test_errors_of_the_vault_are_store_errors():
    shell = FakeShell()
    secrets = ShellSecretStore(shell.vault)
    shell.vault.fail = True
    for call in (lambda: secrets.get("a"), lambda: secrets.set("a", "hidden"), lambda: secrets.delete("a")):
        with pytest.raises(StoreError, match="secure storage"):
            call()
    secrets.discard()
