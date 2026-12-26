"""Settings API: stored values, access only from the same computer, unusable files."""

import json
from dataclasses import replace

import httpx2
import pytest

from jl_teacher import create_app
from jl_teacher.files import StoreError
from jl_teacher.llm.client import OpenAICompatibleClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.settings_store import SettingsStore
from jl_teacher.web.cancellation import EXTENSION_KEY, REQUEST_ID_HEADER
from jl_teacher.web.common import RUNTIME_KEY

KEY = "new-key-123"
UNSET = {"model": None, "effort": None}
NOTHING = {
    "base_url": None,
    "model": None,
    "recognition": UNSET,
    "chat": UNSET,
    "correction": UNSET,
    "conversation": UNSET,
}


@pytest.fixture
def folder(settings):
    return settings.db_path.parent


@pytest.fixture
def used(app):
    """The settings of the next request."""
    return lambda: app.extensions[RUNTIME_KEY].current().settings


def _put(client, provider="gemini", **values):
    return client.put("/api/settings", json={"provider": provider, "llm": {}, **values})


def _gemini(state) -> dict:
    return state["providers"]["gemini"]


def test_nothing_stored(client):
    response = client.get("/api/settings")
    state = response.get_json()
    assert (state["problem"], state["provider"]) == (None, "gemini")
    assert (_gemini(state)["key_source"], _gemini(state)["llm"]) == ("env", NOTHING)
    assert _gemini(state)["fallback"]["chat"] == {
        "model": {"value": "gemini-3.5-flash-lite", "source": "default"},
        "effort": {"value": "low", "source": "default"},
    }
    assert "test-key" not in response.get_data(as_text=True)


def test_values_from_env_are_marked(settings):
    client = create_app(replace(settings, model_chat="m", reasoning_effort_chat=None)).test_client()
    assert _gemini(client.get("/api/settings").get_json())["fallback"]["chat"] == {
        "model": {"value": "m", "source": "env"},
        "effort": {"value": "", "source": "env"},
    }


def test_changes_apply_at_once_and_after_a_restart(client, used, settings):
    llm = {"model": " all ", "chat": {"model": "other", "effort": ""}}
    response = _put(client, llm=llm, api_key=f" {KEY}\n")
    state = _gemini(response.get_json())
    assert (state["key_source"], state["llm"]["model"]) == ("ui", "all")
    assert state["llm"]["chat"] == {"model": "other", "effort": ""}
    assert KEY not in response.get_data(as_text=True) + client.get("/api/settings").get_data(as_text=True)
    for result in (used(), create_app(settings).extensions[RUNTIME_KEY].current().settings):
        assert (result.llm_api_key, result.model_chat, result.model_correction) == (KEY, "other", "all")
        assert result.reasoning_effort_chat is None


def test_key_is_kept_until_it_is_removed(client, used):
    _put(client, api_key=KEY)
    _put(client, llm={"model": "m"})
    assert used().llm_api_key == KEY
    state = _gemini(_put(client, api_key="").get_json())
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
        ({"llm": {"base_url": "http://example.com"}}, "llm.base_url"),
        ({"llm": {"base_url": "https://example.com/" + "a" * 500}}, "llm.base_url"),
        ({"provider": "unknown"}, "provider"),
        ({"provider": "azure", "llm": {"model": "m"}}, "llm.base_url"),
        ({"provider": "azure", "llm": {"base_url": "https://a.openai.azure.com/openai/v1"}}, "llm.model"),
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


def _secrets(folder) -> dict:
    path = folder / "secrets.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def test_every_provider_keeps_its_values(client, used, folder):
    _put(client, api_key="g", llm={"model": "gemini-model"})
    state = _put(client, "openai", api_key="o", llm={"chat": {"model": "gpt"}}).get_json()
    assert state["provider"] == "openai"
    assert (used().llm_provider, used().llm_api_key, used().model_chat) == ("openai", "o", "gpt")
    assert used().speech_api_key == "g"
    assert _gemini(state)["llm"]["model"] == "gemini-model"
    _put(client, llm=_gemini(state)["llm"])
    assert (used().llm_provider, used().llm_api_key, used().model_chat) == ("gemini", "g", "gemini-model")
    assert _secrets(folder) == {"llm_api_key@generativelanguage.googleapis.com": "g", "llm_api_key@api.openai.com": "o"}


def test_new_host_needs_its_key_again(client, used, folder):
    _put(client, "other", api_key="a", llm={"base_url": "https://a.example.com/v1/chat/completions", "model": "m"})
    assert (used().llm_base_url, used().llm_api_key) == ("https://a.example.com/v1/", "a")
    state = _put(client, "other", llm={"base_url": "http://localhost:11434/v1", "model": "m"}).get_json()
    assert state["providers"]["other"]["key_source"] is None
    assert used().llm_api_key == ""
    assert _secrets(folder) == {}


def test_reset_removes_the_values_of_all_providers(client, used, folder):
    _put(client, api_key="g", llm={"model": "m"})
    _put(client, "openai", api_key="o")
    state = client.post("/api/settings/reset").get_json()
    assert (state["provider"], _gemini(state)["llm"]) == ("gemini", NOTHING)
    assert state["providers"]["openai"]["key_source"] is None
    assert used().llm_api_key == "test-key"
    assert _secrets(folder) == {}


@pytest.fixture
def listed(monkeypatch):
    """The endpoints of the requests for models."""
    endpoints = []

    def list_models(endpoint):
        endpoints.append(endpoint)
        if endpoint.headers is None:
            raise LLMError("No key")
        return ["a", "b"]

    monkeypatch.setattr("jl_teacher.web.settings.list_models", list_models)
    return endpoints


def _models(client, provider="gemini", **values):
    return client.post("/api/settings/models", json={"provider": provider, "llm": {}, **values})


def test_models_of_values_that_are_not_saved(client, listed, used, folder):
    url = "https://a.openai.azure.com/openai/v1/"
    response = _models(client, "azure", api_key=KEY, llm={"base_url": url})
    assert response.get_json() == {"models": ["a", "b"]}
    assert (listed[0].base_url, listed[0].headers) == (url, {"api-key": KEY})
    assert used().llm_provider == "gemini"
    assert not list(folder.glob("*.json"))


def test_models_with_the_present_key(client, listed):
    assert _models(client).status_code == 200
    assert listed[0].headers == {"Authorization": "Bearer test-key"}


def test_models_without_a_key_or_address(client, listed):
    assert (_models(client, "openai").status_code, _models(client, "openai").get_json()) == (502, {"error": "No key"})
    assert list(_models(client, "azure").get_json()["fields"]) == ["llm.base_url"]


@pytest.mark.parametrize("name", ["settings.json", "secrets.json"])
def test_unusable_file_is_reported_and_only_replaced_on_request(settings, folder, name):
    (folder / name).write_text("{", encoding="utf-8")
    client = create_app(settings).test_client()
    state = client.get("/api/settings").get_json()
    assert name in state["problem"]
    assert _gemini(state)["key_source"] == "env"
    assert _put(client, llm={"model": "m"}).status_code == 500
    assert (folder / name).read_text(encoding="utf-8") == "{"

    assert client.post("/api/settings/discard").get_json()["problem"] is None
    assert (folder / f"{name}.bak").read_text(encoding="utf-8") == "{"
    assert _gemini(_put(client, api_key=KEY).get_json())["key_source"] == "ui"


def test_discard_keeps_usable_settings(client, folder):
    _put(client, api_key=KEY, llm={"model": "m"})
    state = client.post("/api/settings/discard").get_json()
    assert (_gemini(state)["key_source"], _gemini(state)["llm"]["model"]) == ("ui", "m")
    stored = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    assert stored["providers"]["gemini"]["model"] == "m"
    assert not list(folder.glob("*.bak"))


@pytest.mark.parametrize("address", ["192.168.1.7", "::ffff:192.168.1.7", "", "unknown"])
@pytest.mark.parametrize(
    ("method", "path"),
    [("get", ""), ("put", ""), ("post", "/discard"), ("post", "/reset"), ("post", "/models"), ("post", "/test")],
)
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
    assert client.put("/api/settings", json={"provider": "gemini", "llm": {}}, headers=headers).status_code == 403


def test_page_asks_for_the_setup_only_without_a_key(client, settings):
    assert "data-needs-setup" not in client.get("/").get_data(as_text=True)
    other = create_app(replace(settings, llm_api_key="", speech_api_key="")).test_client()
    assert "data-needs-setup" in other.get("/").get_data(as_text=True)
    assert "data-needs-setup" not in other.get("/", environ_base={"REMOTE_ADDR": "192.168.1.7"}).get_data(as_text=True)


def test_connection_test_uses_values_that_are_not_saved(client, used, folder, monkeypatch):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx2.Response(401, json={"error": {"message": f"Incorrect API key provided: {KEY}"}})

    monkeypatch.setattr(
        "jl_teacher.web.settings.OpenAICompatibleClient",
        lambda endpoint, memory: OpenAICompatibleClient(endpoint, httpx2.MockTransport(handle), memory),
    )
    response = client.post("/api/settings/test", json={"provider": "openai", "llm": {}, "api_key": KEY})
    assert response.get_json()["checks"] == [
        {
            "function": "chat",
            "status": "error",
            "message": "The OpenAI API key is not valid. Please check it in the settings.",
        }
    ]
    assert requests[0].headers["Authorization"] == f"Bearer {KEY}"
    assert used().llm_provider == "gemini"
    assert not list(folder.glob("*.json"))
    assert list(client.post("/api/settings/test", json={"provider": "other", "llm": {}}).get_json()["fields"]) == [
        "llm.base_url",
        "llm.model",
    ]


def test_cancelled_connection_test_sends_nothing_more(client, app, llm, monkeypatch):
    def stream(*_args):
        app.extensions[EXTENSION_KEY].cancel("request-1")
        yield "OK"

    monkeypatch.setattr(llm, "stream", stream)
    monkeypatch.setattr("jl_teacher.web.settings.OpenAICompatibleClient", lambda _endpoint, memory: llm)
    body = {"provider": "gemini", "llm": {}}
    checks = client.post("/api/settings/test", json=body, headers={REQUEST_ID_HEADER: "request-1"}).get_json()["checks"]
    assert [check["status"] for check in checks] == ["error"]
    assert not llm.calls
