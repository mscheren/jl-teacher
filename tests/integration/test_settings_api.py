"""Settings API: stored values, access only from the same computer, unusable files."""

import json
from dataclasses import replace

import pytest

from jl_teacher import create_app
from jl_teacher.files import StoreError
from jl_teacher.settings_store import SettingsStore
from jl_teacher.web.common import RUNTIME_KEY

KEY = "new-key-123"
UNSET = {"model": None, "effort": None}
NOTHING = {"model": None, "recognition": UNSET, "chat": UNSET, "correction": UNSET, "conversation": UNSET}


@pytest.fixture
def folder(settings):
    return settings.db_path.parent


@pytest.fixture
def used(app):
    """The settings of the next request."""
    return lambda: app.extensions[RUNTIME_KEY].current().settings


def _put(client, **values):
    return client.put("/api/settings", json={"llm": None, **values})


def test_nothing_stored(client):
    response = client.get("/api/settings")
    state = response.get_json()
    assert (state["problem"], state["has_key"], state["key_source"], state["llm"]) == (None, True, "env", NOTHING)
    assert state["fallback"]["chat"] == {
        "model": {"value": "gemini-3.5-flash-lite", "source": "default"},
        "effort": {"value": "low", "source": "default"},
    }
    assert "test-key" not in response.get_data(as_text=True)


def test_values_from_env_are_marked(settings):
    client = create_app(replace(settings, model_chat="m", reasoning_effort_chat=None)).test_client()
    assert client.get("/api/settings").get_json()["fallback"]["chat"] == {
        "model": {"value": "m", "source": "env"},
        "effort": {"value": "", "source": "env"},
    }


def test_changes_apply_at_once_and_after_a_restart(client, used, settings):
    llm = {"model": " all ", "chat": {"model": "other", "effort": ""}}
    response = _put(client, llm=llm, api_key=f" {KEY}\n")
    state = response.get_json()
    assert (state["has_key"], state["key_source"], state["llm"]["model"]) == (True, "ui", "all")
    assert state["llm"]["chat"] == {"model": "other", "effort": ""}
    assert KEY not in response.get_data(as_text=True) + client.get("/api/settings").get_data(as_text=True)
    for result in (used(), create_app(settings).extensions[RUNTIME_KEY].current().settings):
        assert (result.llm_api_key, result.model_chat, result.model_correction) == (KEY, "other", "all")
        assert result.reasoning_effort_chat is None


def test_key_is_kept_until_it_is_removed(client, used):
    _put(client, api_key=KEY)
    _put(client, llm={"model": "m"})
    assert used().llm_api_key == KEY
    state = _put(client, api_key="").get_json()
    assert (state["key_source"], state["llm"]) == ("env", NOTHING)
    assert (used().llm_api_key, used().model_chat) == ("test-key", "gemini-3.5-flash-lite")


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"api_key": "ab cd"}, "api_key"),
        ({"api_key": "鍵"}, "api_key"),
        ({"api_key": "a" * 1001}, "api_key"),
        ({"llm": {"model": " "}}, "llm.model"),
        ({"llm": {"chat": {"model": "m" * 201}}}, "llm.chat.model"),
        ({"llm": {"chat": {"effort": "extreme"}}}, "llm.chat.effort"),
        ({"llm": {"other": {}}}, "llm.other"),
    ],
)
def test_invalid_values_are_named_and_nothing_is_saved(client, folder, caplog, values, field):
    valid = {"api_key": KEY, "llm": {"correction": {"model": "m"}}}
    response = _put(client, **{**valid, **values})
    assert response.status_code == 400
    assert list(response.get_json()["fields"]) == [field]
    assert not list(folder.glob("*.json"))
    assert KEY not in response.get_data(as_text=True) + caplog.text


@pytest.mark.parametrize("body", [b"", b"[]", b"{}"])
def test_invalid_body(client, body):
    assert client.put("/api/settings", data=body, content_type="application/json").status_code == 400


def test_failed_write_restores_the_key(client, used, folder, monkeypatch):
    _put(client, api_key="old-key")

    def fail(*_args):
        raise StoreError("Disk full")

    monkeypatch.setattr(SettingsStore, "save", fail)
    response = _put(client, api_key=KEY)
    assert (response.status_code, response.get_json()) == (500, {"error": "Disk full"})
    assert used().llm_api_key == "old-key"
    assert KEY not in (folder / "secrets.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["settings.json", "secrets.json"])
def test_unusable_file_is_reported_and_only_replaced_on_request(settings, folder, name):
    (folder / name).write_text("{", encoding="utf-8")
    client = create_app(settings).test_client()
    state = client.get("/api/settings").get_json()
    assert name in state["problem"]
    assert state["key_source"] == "env"
    assert _put(client, llm={"model": "m"}).status_code == 500
    assert (folder / name).read_text(encoding="utf-8") == "{"

    assert client.post("/api/settings/discard").get_json()["problem"] is None
    assert (folder / f"{name}.bak").read_text(encoding="utf-8") == "{"
    assert _put(client, api_key=KEY).get_json()["key_source"] == "ui"


def test_discard_keeps_usable_settings(client, folder):
    _put(client, api_key=KEY, llm={"model": "m"})
    state = client.post("/api/settings/discard").get_json()
    assert (state["key_source"], state["llm"]["model"]) == ("ui", "m")
    assert json.loads((folder / "settings.json").read_text(encoding="utf-8"))["llm"]["model"] == "m"
    assert not list(folder.glob("*.bak"))


@pytest.mark.parametrize("address", ["192.168.1.7", "::ffff:192.168.1.7", "", "unknown"])
@pytest.mark.parametrize(("method", "path"), [("get", ""), ("put", ""), ("post", "/discard")])
def test_other_devices_have_no_access(client, method, path, address):
    response = client.open(f"/api/settings{path}", method=method, environ_base={"REMOTE_ADDR": address})
    assert response.status_code == 403
    assert "only available on the computer" in response.get_json()["error"]


@pytest.mark.parametrize("address", ["127.0.0.1", "127.0.0.2", "::1", "::ffff:127.0.0.1"])
def test_same_computer_has_access(client, address):
    assert client.get("/api/settings", environ_base={"REMOTE_ADDR": address}).status_code == 200


def test_foreign_host_name_on_this_computer_has_no_access(app, client):
    app.config["TRUSTED_HOSTS"] = None  # as with --host
    assert client.get("/", headers={"Host": "example.com"}).status_code == 200
    headers = {"Host": "example.com", "Origin": "http://example.com"}
    assert client.put("/api/settings", json={"llm": None}, headers=headers).status_code == 403


def test_page_asks_for_the_setup_only_without_a_key(client, settings):
    assert "data-needs-setup" not in client.get("/").get_data(as_text=True)
    other = create_app(replace(settings, llm_api_key="", speech_api_key="")).test_client()
    assert "data-needs-setup" in other.get("/").get_data(as_text=True)
    assert "data-needs-setup" not in other.get("/", environ_base={"REMOTE_ADDR": "192.168.1.7"}).get_data(as_text=True)
