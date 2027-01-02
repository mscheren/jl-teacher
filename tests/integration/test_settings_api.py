"""Settings API: stored values, access only from the same computer, unusable files."""

import io
import json
from dataclasses import replace
from datetime import UTC, datetime

import httpx2
import pytest

from jl_teacher import create_app
from jl_teacher.catalogue import Text
from jl_teacher.config import DEFAULT_EFFORTS, DEFAULT_MODEL
from jl_teacher.files import StoreError
from jl_teacher.llm.client import OpenAICompatibleClient
from jl_teacher.llm.errors import InvalidKeyError, LLMError
from jl_teacher.llm.transport import NO_API_KEY
from jl_teacher.services.settings import MAX_KEY_LENGTH
from jl_teacher.settings_store import FocusSettings, LearnerSettings, SettingsStore
from jl_teacher.web.cancellation import CANCELLED, EXTENSION_KEY, REQUEST_ID_HEADER
from jl_teacher.web.common import RUNTIME_KEY
from jl_teacher.web.settings import ONLY_LOCAL
from jl_teacher.web.speech import SWITCHED_OFF
from tests.fakes import WEBM, with_models

KEY = "new-key-123"
SECTIONS = {"language": None, "level": "N2", "llm": {}, "speech": {}, "learner": {}, "focus": {}, "reminders": {}}
UNSET = {"model": None, "effort": None}
NOTHING = {
    "base_url": None,
    "model": None,
    "recognition": UNSET,
    "chat": UNSET,
    "correction": UNSET,
    "conversation": UNSET,
    "focus": UNSET,
}


@pytest.fixture
def folder(settings):
    return settings.db_path.parent


@pytest.fixture
def used(app):
    """The settings of the next request."""
    return lambda: app.extensions[RUNTIME_KEY].current().settings


def _put(client, provider="gemini", **values):
    return client.put("/api/settings", json={"provider": provider, **SECTIONS, **values})


def _gemini(state) -> dict:
    return state["providers"]["gemini"]


def test_nothing_stored(client):
    response = client.get("/api/settings")
    state = response.get_json()
    assert (state["problem"], state["provider"]) == (None, "gemini")
    assert (_gemini(state)["key_source"], _gemini(state)["llm"]) == ("env", NOTHING)
    assert _gemini(state)["fallback"]["chat"] == {
        "model": {"value": DEFAULT_MODEL, "source": "default"},
        "effort": {"value": DEFAULT_EFFORTS["chat"], "source": "default"},
    }
    assert "test-key" not in response.get_data(as_text=True)


def test_values_from_env_are_marked(settings):
    client = create_app(with_models(settings, chat={"model": "m", "effort": None})).test_client()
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
        assert (result.llm_api_key, result.models["correction"].model) == (KEY, "all")
        assert result.models["chat"] == ("other", None)


def test_key_is_kept_until_it_is_removed(client, used):
    _put(client, api_key=KEY)
    _put(client, llm={"model": "m"})
    assert used().llm_api_key == KEY
    state = _gemini(_put(client, api_key="").get_json())
    assert (state["key_source"], state["llm"]) == ("env", NOTHING)
    assert (used().llm_api_key, used().models["chat"].model) == ("test-key", DEFAULT_MODEL)


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"api_key": "ab cd"}, "api_key"),
        ({"api_key": "鍵"}, "api_key"),
        ({"api_key": "a" * (MAX_KEY_LENGTH + 1)}, "api_key"),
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
    error = Text("file.not_written", path="settings.json", reason="Disk full")
    _put(client, api_key="old-key")

    def fail(*_args):
        raise StoreError(error)

    monkeypatch.setattr(SettingsStore, "save", fail)
    response = _put(client, api_key=KEY)
    assert (response.status_code, response.get_json()) == (500, {"error": str(error)})
    assert used().llm_api_key == "old-key"
    assert list(_secrets(folder).values()) == ["old-key"]


def _secrets(folder) -> dict:
    path = folder / "secrets.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def test_every_provider_keeps_its_values(client, used, folder):
    _put(client, api_key="g", llm={"model": "gemini-model"})
    state = _put(client, "openai", api_key="o", llm={"chat": {"model": "gpt"}}).get_json()
    assert state["provider"] == "openai"
    assert (used().llm_provider, used().llm_api_key, used().models["chat"].model) == ("openai", "o", "gpt")
    assert (used().speech_service, used().speech_api_key) == ("openai", "o")
    assert _gemini(state)["llm"]["model"] == "gemini-model"
    _put(client, llm=_gemini(state)["llm"])
    assert (used().llm_provider, used().llm_api_key, used().models["chat"].model) == ("gemini", "g", "gemini-model")
    assert _secrets(folder) == {"llm_api_key@generativelanguage.googleapis.com": "g", "llm_api_key@api.openai.com": "o"}


def test_speech_service_with_its_own_key(client, used, folder):
    values = {"base_url": "https://speech.example.com/v1/audio/transcriptions", "model": "whisper"}
    speech = {"service": "openai", "services": {"openai": values}}
    response = _put(client, speech=speech, speech_api_key=KEY)
    assert KEY not in response.get_data(as_text=True)
    state = response.get_json()["speech"]
    assert (state["is_on"], state["service"], state["services"]["openai"]["key_source"]) == (True, "openai", "ui")
    assert (used().speech_base_url, used().model_transcription) == ("https://speech.example.com/v1/", "whisper")
    assert (used().llm_api_key, used().speech_api_key) == ("test-key", KEY)
    _put(client)
    assert (used().speech_service, used().speech_api_key) == ("gemini", "test-key")
    assert _secrets(folder) == {}


def test_common_host_has_one_key(client, used, folder):
    _put(client, api_key="g", speech_api_key="other")
    assert (used().llm_api_key, used().speech_api_key) == ("g", "g")
    assert _secrets(folder) == {"llm_api_key@generativelanguage.googleapis.com": "g"}


def test_errors_of_the_speech_service_are_named(client):
    speech = {"service": "openai", "services": {"openai": {"base_url": "http://example.com"}}}
    assert list(_put(client, speech=speech).get_json()["fields"]) == ["speech.services.openai.base_url"]


def test_voice_input_can_be_switched_off(client):
    def is_on(address="127.0.0.1"):
        return 'data-voice-input="on"' in client.get("/", environ_base={"REMOTE_ADDR": address}).get_data(as_text=True)

    assert is_on()
    assert _put(client, speech={"service": "off"}).get_json()["speech"]["is_on"] is False
    assert (is_on(), is_on("192.168.1.7")) == (False, False)
    response = client.post("/api/transcriptions", data={"audio": (io.BytesIO(WEBM), "a.webm")})
    assert (response.status_code, response.get_json()) == (409, {"error": str(SWITCHED_OFF)})
    _put(client)
    assert is_on()


def test_reminders(client, used):
    state = client.get("/api/settings").get_json()
    assert (state["reminders"]["is_on"], state["focus"]["points"], state["has_alerts"]) == (
        False,
        FocusSettings().points,
        False,
    )
    reminders = {"is_on": True, "summary_time": "05:30", "alert_times": ["07:00", "19:00"], "weekdays": [0, 4, 0]}
    focus = {"days": "14", "kinds": ["correction"]}
    state = _put(client, reminders=reminders, focus=focus).get_json()
    assert state["reminders"] == {**state["reminders"], **reminders, "weekdays": [0, 4]}
    assert (used().reminders.alert_times, used().reminders.is_on) == (("07:00", "19:00"), True)
    assert (used().focus.days, used().focus.kinds) == (14, ("correction",))
    client.post("/api/settings/reset")
    assert (used().reminders.is_on, used().focus.days) == (False, FocusSettings().days)


def test_profile_of_the_learner(client, used):
    learner = {"name": " Ana ", "profession": "nurse", "goal": "JLPT N4"}
    state = _put(client, learner=learner).get_json()
    assert state["learner"] == {**learner, "name": "Ana"} == used().learner.model_dump()
    client.post("/api/settings/reset")
    assert used().learner == LearnerSettings()


def test_passed_times_do_not_count_after_a_change_of_the_schedule(client, conn):
    def checked_until():
        row = conn.execute("SELECT checked_until FROM reminder_state").fetchone()
        return row and row["checked_until"]

    _put(client)
    assert checked_until() is None
    before = datetime.now(UTC).isoformat()
    _put(client, reminders={"is_on": True})
    changed = checked_until()
    assert changed > before
    _put(client, reminders={"is_on": True}, focus={"days": 14})
    assert checked_until() == changed


@pytest.mark.parametrize(
    ("section", "values", "field"),
    [
        ("reminders", {"summary_time": "24:00"}, "reminders.summary_time"),
        ("reminders", {"summary_time": ""}, "reminders.summary_time"),
        ("reminders", {"alert_times": ["08:00", "8:00"]}, "reminders.alert_times.1"),
        ("reminders", {"alert_times": []}, "reminders.alert_times"),
        ("reminders", {"weekdays": []}, "reminders.weekdays"),
        ("reminders", {"weekdays": [7]}, "reminders.weekdays.0"),
        ("focus", {"days": "0"}, "focus.days"),
        ("focus", {"days": ""}, "focus.days"),
        ("focus", {"points": "11"}, "focus.points"),
        ("focus", {"kinds": []}, "focus.kinds"),
        ("learner", {"goal": "a" * 501}, "learner.goal"),
        ("learner", {"name": "a" * 51}, "learner.name"),
    ],
)
def test_invalid_values_of_a_section(client, section, values, field):
    assert list(_put(client, **{section: values}).get_json()["fields"]) == [field]


def test_model_of_the_learning_focus(client, used):
    def options(**llm):
        _put(client, llm=llm)
        return used().models["focus"]

    effort = DEFAULT_EFFORTS["chat"]
    assert options() == (DEFAULT_MODEL, effort)
    assert options(model="all") == ("all", effort)
    assert options(model="all", chat={"model": "chat", "effort": "high"}) == ("chat", "high")
    assert options(chat={"effort": ""}) == (DEFAULT_MODEL, None)
    assert options(chat={"model": "chat"}, focus={"model": "own", "effort": "medium"}) == ("own", "medium")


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
            raise LLMError(NO_API_KEY)
        return ["a", "b"]

    monkeypatch.setattr("jl_teacher.web.settings.list_models", list_models)
    return endpoints


def _models(client, provider="gemini", **values):
    return client.post("/api/settings/models", json={"provider": provider, **SECTIONS, **values})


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
    assert (_models(client, "openai").status_code, _models(client, "openai").get_json()) == (
        502,
        {"error": str(NO_API_KEY), "page": "settings"},
    )
    assert list(_models(client, "azure").get_json()["fields"]) == ["llm.base_url"]


def _put_key(client, key=KEY, provider="gemini"):
    return client.put("/api/settings/key", json={"provider": provider, "api_key": key})


def test_key_of_the_guided_setup(client, listed, used):
    _put(client, "openai", language="de", api_key="openai-key", llm={"model": "m"})
    response = _put_key(client, f" {KEY}\n")
    assert listed[0].headers == {"Authorization": f"Bearer {KEY}"}
    assert (used().llm_provider, used().llm_api_key, used().language) == ("gemini", KEY, "de")
    assert KEY not in response.get_data(as_text=True)
    state = response.get_json()["providers"]
    assert (state["gemini"]["key_source"], state["openai"]["key_source"]) == ("ui", "ui")
    assert state["openai"]["llm"]["model"] == "m"


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (InvalidKeyError(Text("model.invalid_key", provider="x")), Text("setup.key_refused", provider="Google Gemini")),
        (LLMError(NO_API_KEY), NO_API_KEY),
    ],
)
def test_key_that_does_not_work_is_not_stored(client, used, folder, monkeypatch, caplog, error, text):
    def refuse(_endpoint):
        raise error

    monkeypatch.setattr("jl_teacher.web.settings.list_models", refuse)
    response = _put_key(client)
    assert (response.status_code, response.get_json()["error"]) == (502, str(text))
    assert used().llm_api_key == "test-key"
    assert not list(folder.glob("*.json"))
    assert KEY not in caplog.text


@pytest.mark.parametrize(
    ("key", "provider", "field"),
    [
        ("", "gemini", "api_key"),
        (" ", "gemini", "api_key"),
        ("a b", "gemini", "api_key"),
        (KEY, "x", "provider"),
        (KEY, "azure", "llm.base_url"),
    ],
)
def test_invalid_key_is_not_sent(client, listed, key, provider, field):
    response = _put_key(client, key, provider)
    assert response.status_code == 400
    assert field in response.get_json()["fields"]
    assert not listed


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
    [
        ("get", ""),
        ("put", ""),
        ("put", "/key"),
        ("post", "/discard"),
        ("post", "/reset"),
        ("post", "/models"),
        ("post", "/test"),
    ],
)
def test_other_devices_have_no_access(client, method, path, address):
    response = client.open(f"/api/settings{path}", method=method, environ_base={"REMOTE_ADDR": address})
    assert response.status_code == 403
    assert response.get_json()["error"] == str(ONLY_LOCAL)


@pytest.mark.parametrize("address", ["127.0.0.1", "127.0.0.2", "::1", "::ffff:127.0.0.1"])
def test_same_computer_has_access(client, address):
    assert client.get("/api/settings", environ_base={"REMOTE_ADDR": address}).status_code == 200


def test_foreign_host_name_on_this_computer_has_no_access(app, client):
    app.config["TRUSTED_HOSTS"] = None  # as with --host
    assert client.get("/", headers={"Host": "example.com"}).status_code == 200
    headers = {"Host": "example.com", "Origin": "http://example.com"}
    assert client.put("/api/settings", json={"provider": "gemini", **SECTIONS}, headers=headers).status_code == 403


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
    response = client.post(
        "/api/settings/test", json={"provider": "openai", **SECTIONS, "speech": {"service": "off"}, "api_key": KEY}
    )
    assert response.get_json()["checks"] == [
        {
            "function": "chat",
            "status": "error",
            "messages": ["The OpenAI API key is not valid. Please check it in the settings."],
        }
    ]
    assert requests[0].headers["Authorization"] == f"Bearer {KEY}"
    assert used().llm_provider == "gemini"
    assert not list(folder.glob("*.json"))
    assert list(client.post("/api/settings/test", json={"provider": "other", **SECTIONS}).get_json()["fields"]) == [
        "llm.base_url",
        "llm.model",
    ]


def test_cancelled_connection_test_sends_nothing_more(client, app, llm, transcriber, monkeypatch):
    def stream(*_args):
        app.extensions[EXTENSION_KEY].cancel("request-1")
        yield "OK"

    monkeypatch.setattr(llm, "stream", stream)
    monkeypatch.setattr("jl_teacher.web.settings.OpenAICompatibleClient", lambda _endpoint, memory: llm)
    monkeypatch.setattr("jl_teacher.web.settings.create_transcriber", lambda _settings: transcriber)
    body = {"provider": "gemini", **SECTIONS}
    checks = client.post("/api/settings/test", json=body, headers={REQUEST_ID_HEADER: "request-1"}).get_json()["checks"]
    assert [check["function"] for check in checks if check["messages"] == [str(CANCELLED)]] == ["chat", "speech"]
    assert not llm.calls
    assert not transcriber.calls


def test_language_of_the_interface(client):
    assert '<html lang="en"' in client.get("/").get_data(as_text=True)
    state = _put(client, language="de").get_json()
    assert (state["language"]["used"], state["language"]["default"]) == ("de", "en")
    assert '<html lang="de"' in client.get("/").get_data(as_text=True)
    assert client.get("/api/sessions/99").get_json() == {"error": "Sitzung nicht gefunden."}
    assert _put(client, language=None).get_json()["language"]["used"] == "en"


@pytest.mark.parametrize("language", ["xx", "../en", ""])
def test_unknown_language_is_rejected(client, language):
    response = _put(client, language=language)
    assert (response.status_code, response.get_json()["fields"]) == (400, {"language": "Please select a language."})


@pytest.fixture
def new_client(settings):
    """The app before the first start: without a level."""
    return create_app(replace(settings, level=None)).test_client()


def _asks_for_a_level(client, **options) -> bool:
    return 'id="profile-dialog"' in client.get("/", **options).get_data(as_text=True)


def _choose(client, level: str | None = "N4", language="en"):
    return client.put("/api/settings/profile", json={"language": language, "level": level})


def test_page_asks_for_the_level_until_there_is_one(new_client, client):
    assert not _asks_for_a_level(client)
    assert _asks_for_a_level(new_client)
    assert not _asks_for_a_level(new_client, environ_base={"REMOTE_ADDR": "192.168.1.7"})
    state = _choose(new_client).get_json()
    assert state["level"] == {"used": "N4", "is_chosen": True}
    assert not _asks_for_a_level(new_client)
    assert new_client.post("/api/settings/reset").get_json()["level"]["is_chosen"] is False
    assert _asks_for_a_level(new_client)


def test_language_can_be_chosen_before_the_level(new_client):
    assert _choose(new_client, level=None, language="de").get_json()["language"]["used"] == "de"
    assert _asks_for_a_level(new_client)


def test_choice_keeps_the_other_settings(client, folder):
    _put(client, "openai", llm={"model": "m"}, api_key=KEY)
    _choose(client)
    stored = SettingsStore(folder).load()
    assert (stored.level, stored.provider, stored.providers["openai"].model) == ("N4", "openai", "m")
    assert client.get("/api/settings").get_json()["providers"]["openai"]["key_source"] == "ui"


@pytest.mark.parametrize("values", [{"level": "N6"}, {"language": "xx"}, {"level": ""}])
def test_unknown_choice_is_rejected(new_client, values):
    assert _choose(new_client, **values).status_code == 400
    assert _asks_for_a_level(new_client)


def test_damaged_settings_are_repaired_before_the_choice(new_client, folder):
    (folder / "settings.json").write_text("{", encoding="utf-8")
    assert not _asks_for_a_level(new_client)
    new_client.post("/api/settings/discard")
    assert _asks_for_a_level(new_client)


def test_level_applies_to_the_next_request(client, used):
    _put(client, level="N5")
    assert used().profile.name == "N5"
