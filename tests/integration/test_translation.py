"""Errors reach the browser in the language of the interface."""

import json

import pytest

from jl_teacher.catalogue import Catalogue
from jl_teacher.storage.base import LoginError
from jl_teacher.storage.folder import FolderStorage
from jl_teacher.storage.webdav import WRONG_LOGIN
from jl_teacher.web import responses
from tests.device import Device


class _Keys(Catalogue):
    """Shows the keys instead of the texts."""

    def text(self, key, /, **values):
        return f"<{key}>"


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(responses, "_texts", lambda: _Keys("xx", {}, {}))


@pytest.mark.parametrize(
    ("path", "status", "key"),
    [("/api/sessions/99", 404, "error.no_session"), ("/api/unknown", 404, "error.no_address")],
)
def test_missing_addresses(client, path, status, key):
    response = client.get(path)
    assert (response.status_code, response.get_json()) == (status, {"error": f"<{key}>"})


def test_wrong_method(client):
    response = client.delete("/api/sessions")
    assert (response.status_code, response.get_json()) == (405, {"error": "<error.request>"})


@pytest.mark.parametrize(
    ("values", "key"),
    [
        ({"base_url": "http://example.com/v1"}, "address.key_not_encrypted"),
        ({"base_url": "x" * 501}, "error.long_text"),
        ({"base_url": 5}, "settings.invalid_value"),
    ],
)
def test_fields_of_the_settings(client, values, key):
    sections = {"language": None, "level": "N2", "speech": {}, "learner": {}, "focus": {}, "reminders": {}}
    response = client.put("/api/settings", json={"provider": "other", "llm": values, **sections})
    assert response.get_json() == {"error": "<settings.invalid>", "fields": {"llm.base_url": f"<{key}>"}}


def test_stream_of_a_chat(client, llm):
    llm.fail = {"stream"}
    session = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]
    response = client.post(f"/api/sessions/{session['id']}/messages", data={"content": "?"})
    last = json.loads(response.get_data(as_text=True).splitlines()[-1])
    assert last == {"type": "error", "message": "<model.unavailable>"}


def test_state_of_the_storage(settings, llm, tmp_path, monkeypatch):
    def fail(_):
        raise LoginError(WRONG_LOGIN)

    device = Device(settings, llm)
    folder = tmp_path / "storage"
    folder.mkdir()
    device.connect(folder)
    monkeypatch.setattr(FolderStorage, "list", fail)
    assert device.sync()["error"] == "<webdav.wrong_login>"


def test_damaged_settings(settings, client):
    settings.db_path.with_name("settings.json").write_text("{", encoding="utf-8")
    assert client.get("/api/settings").get_json()["problem"] == "<file.settings_damaged>"
