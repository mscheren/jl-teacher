"""Login at the simulated Google Drive through the API, and the synchronization with it."""

import json
import logging
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest

from jl_teacher import create_app
from jl_teacher.catalogue import Text
from jl_teacher.secret_store import FileSecretStore
from jl_teacher.services import drive_login
from jl_teacher.services.drive_login import CANCELLED
from jl_teacher.storage.base import StorageError
from jl_teacher.storage.oauth import CLIENT_REJECTED, LOGIN_AGAIN, client_secret_name, refresh_token_name
from jl_teacher.web.drive_login import INVALID_LOGIN, OTHER_ACCOUNT
from jl_teacher.web.request_log import hide_query
from jl_teacher.web.storage import INCOMPLETE
from tests.device import Device
from tests.fake_drive import CLIENT_ID, CLIENT_SECRET, EMAIL
from tests.fakes import FakeDictionary, FakeLLMClient

CLIENT = {"type": "google_drive", "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
DRIVE = {"type": "google_drive"}


class DriveDevice(Device):
    """An app that uses the simulated Google Drive."""

    def __init__(self, settings, llm, drive):
        super().__init__(settings, llm)
        self.drive = drive

    def begin(self, client=CLIENT):
        response = self.client.post("/api/storage/login", json=client)
        assert response.status_code == 200, response.get_json()
        return response.get_json()["url"]

    def sign_in(self, client=CLIENT):
        return self.client.get(self.drive.agree(self.begin(client)))

    def connect_drive(self):
        self.sign_in()
        response = self.client.put("/api/storage", json=DRIVE)
        self.wait()
        return response.get_json()

    def secrets(self):
        store = FileSecretStore(self.settings.db_path.parent)
        return store.get(client_secret_name(CLIENT_ID)), store.get(refresh_token_name(CLIENT_ID))


@pytest.fixture
def a(settings, tmp_path, drive):
    return DriveDevice(replace(settings, db_path=tmp_path / "a" / "app.db"), FakeLLMClient(), drive)


@pytest.fixture
def b(settings, tmp_path, drive):
    return DriveDevice(replace(settings, db_path=tmp_path / "b" / "app.db"), FakeLLMClient(), drive)


def test_two_devices(a, b, drive):
    a.add()
    state = a.connect_drive()
    assert state["connection"] == {
        "type": "google_drive",
        "client_id": CLIENT_ID,
        "account_id": drive.account,
        "email": EMAIL,
    }
    assert state["login"] == {"account": None, "error": None, "is_waiting": False}
    b.sign_in()
    assert b.client.post("/api/storage/preview", json=DRIVE).get_json() == {"here": 0, "storage": 1, "both": 0}
    b.connect_drive()
    assert len(b.ids()) == 1
    b.rename(1, "New name")
    b.sync()
    assert a.sync()["error"] is None
    assert a.names() == ["New name"]


def test_login_stores_nothing_before_the_connection(a):
    response = a.sign_in()
    assert (response.status_code, response.location) == (302, "http://localhost/#/settings")
    state = a.state()
    assert (state["connection"], state["login"]["account"]) == (None, EMAIL)
    assert a.secrets() == (None, None)
    state = a.client.delete("/api/storage/login").get_json()
    assert state["login"]["account"] is None
    assert a.client.put("/api/storage", json=DRIVE).status_code == 400


def test_redirect_address_uses_the_port_of_the_app(a):
    url = a.client.post("/api/storage/login", json=CLIENT, base_url="http://localhost:5077").get_json()["url"]
    [address] = parse_qs(urlsplit(url).query)["redirect_uri"]
    assert address == "http://127.0.0.1:5077/api/storage/callback"


def test_secrets_stay_in_their_store(a, caplog):
    caplog.set_level(logging.DEBUG)
    a.connect_drive()
    a.sync()
    secret, token = a.secrets()
    assert secret == CLIENT_SECRET
    texts = [json.dumps(a.state()), (a.settings.db_path.parent / "settings.json").read_text(encoding="utf-8")]
    texts += [caplog.text, a.client.get("/api/settings").text]
    assert not any(value in text for value in (secret, token) for text in texts)


@pytest.mark.parametrize("path", ["/api/storage", "/api/storage/files", "/api/settings/reset"])
def test_disconnect_removes_the_secrets(a, path):
    a.connect_drive()
    a.client.open(path, method="POST" if path.endswith("reset") else "DELETE")
    assert a.state()["connection"] is None
    assert a.secrets() == (None, None)


def test_other_settings_keep_the_login(a):
    a.connect_drive()
    body = {
        "language": None,
        "level": "N2",
        "provider": "openai",
        "llm": {},
        "speech": {},
        "focus": {},
        "reminders": {},
    }
    a.client.put("/api/settings", json=body)
    assert a.secrets()[0] == CLIENT_SECRET


def test_state_is_valid_once(a):
    address = a.drive.agree(a.begin())
    assert a.client.get(address.replace("state=", "state=x")).status_code == 400
    assert a.state()["login"] == {"account": None, "error": None, "is_waiting": False}
    assert a.client.get(address).status_code == 302
    assert a.client.get(address).status_code == 400
    assert a.state()["login"]["account"] == EMAIL


def test_answer_without_a_login(a):
    assert a.client.get("/api/storage/callback?state=&code=x").status_code == 400
    assert a.client.get("/api/storage/callback").status_code == 400


def test_answer_after_the_time_limit(a, monkeypatch):
    monkeypatch.setattr(drive_login, "LOGIN_SECONDS", -1)
    assert a.sign_in().status_code == 400
    assert a.state()["login"]["account"] is None


def test_second_login_replaces_the_first(a):
    first = a.drive.agree(a.begin())
    second = a.drive.agree(a.begin())
    assert a.client.get(first).status_code == 400
    assert a.client.get(second).status_code == 302


def test_user_does_not_agree(a):
    [state] = parse_qs(urlsplit(a.begin()).query)["state"]
    assert a.client.get(f"/api/storage/callback?state={state}&error=access_denied").status_code == 302
    assert a.state()["login"]["error"] == str(CANCELLED)


def test_missing_permission(a, drive):
    drive.scope = "openid"
    a.sign_in()
    assert a.state()["login"]["error"] == str(Text("drive.no_permission"))


def test_wrong_client_secret(a):
    a.sign_in({**CLIENT, "client_secret": "wrong"})
    assert a.state()["login"]["error"] == str(CLIENT_REJECTED)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {**CLIENT, "client_id": "1234"},
        {**CLIENT, "client_secret": " "},
        {**CLIENT, "client_id": "x.apps.googleusercontent.com/../"},
        {**CLIENT, "type": "folder"},
    ],
)
def test_invalid_client(a, body):
    response = a.client.post("/api/storage/login", json=body)
    assert (response.status_code, response.get_json()["error"]) == (400, str(INCOMPLETE))


def test_login_again(a, drive):
    a.add()
    a.connect_drive()
    drive.revoke()
    state = a.sync()
    assert state["needs_login"]
    assert state["error"] == str(LOGIN_AGAIN)
    a.add()
    a.client.get(drive.agree(a.begin(None)))
    a.wait()
    state = a.state()
    assert (state["needs_login"], state["error"], state["login"]["account"]) == (False, None, None)
    assert len([name for name in drive.names() if name.startswith("session.")]) == 2


def test_login_again_with_another_account(a, drive):
    a.connect_drive()
    drive.account = "account-2"
    before = a.secrets()
    a.client.get(drive.agree(a.begin(None)))
    state = a.state()
    assert state["login"]["error"] == str(OTHER_ACCOUNT)
    assert (state["connection"]["account_id"], a.secrets()) == ("account-1", before)


def test_login_with_another_client(a):
    a.connect_drive()
    url = a.begin({**CLIENT, "client_id": f"other-{CLIENT_ID}"})
    assert parse_qs(urlsplit(url).query)["client_id"] == [f"other-{CLIENT_ID}"]


def test_only_from_the_same_computer(a):
    for method, path in (("POST", "login"), ("DELETE", "login"), ("GET", "callback")):
        response = a.client.open(
            f"/api/storage/{path}", method=method, json=CLIENT, environ_base={"REMOTE_ADDR": "192.168.1.9"}
        )
        assert response.status_code == 403


def test_code_is_not_in_the_request_log(a, caplog):
    logger = logging.getLogger("werkzeug")
    with caplog.at_level(logging.INFO, "werkzeug"):
        logger.info('"%s" %s %s', "GET /api/storage/callback?state=s1&code=c1 HTTP/1.1", "302", "-")
        logger.info('"%s" %s %s', "GET /api/storage?since=3 HTTP/1.1", "200", "-")
        logger.info("Text without values")
    assert "GET /api/storage/callback HTTP/1.1" in caplog.text
    assert "since=3" in caplog.text
    assert "c1" not in caplog.text


def test_filter_of_the_request_log_is_added_once():
    logger = logging.getLogger("werkzeug")
    before = list(logger.filters)
    try:
        for path in ("/a", "/a", "/b"):
            hide_query(path)
        assert len(logger.filters) == len(before) + 2
    finally:
        logger.filters = before


@pytest.fixture
def phone(a):
    """The app opens the login page in another browser, which has no access token."""
    a.pages = []
    settings = replace(a.settings, access_token="token")  # noqa: S106
    a.app = create_app(settings, a.llm, FakeDictionary(), open_browser=lambda url: a.pages.append(url))
    a.client = a.app.test_client()
    a.client.set_cookie("jl_token", "token")
    a.browser = a.app.test_client()
    return a


def test_login_in_another_browser(phone, drive):
    assert phone.begin() is None
    assert phone.state()["login"] == {"account": None, "error": None, "is_waiting": True}
    address = drive.agree(phone.pages[0])
    assert phone.browser.get(address.replace("state=", "state=x")).status_code == 400
    response = phone.browser.get(address)
    assert (response.status_code, "return to the app" in response.text) == (200, True)
    assert EMAIL not in response.text
    assert phone.state()["login"] == {"account": EMAIL, "error": None, "is_waiting": False}


def test_other_browser_can_only_finish_the_login(phone):
    for method, path in (
        ("GET", ""),
        ("POST", "/login"),
        ("POST", "/login/answer"),
        ("POST", "/callback"),
        ("PUT", ""),
    ):
        assert phone.browser.open(f"/api/storage{path}", method=method, json=CLIENT).status_code == 403
    assert phone.browser.post("/api/storage/callback").status_code == 403


def test_other_browser_shows_the_error(phone, drive):
    drive.scope = "openid"
    phone.begin()
    response = phone.browser.get(drive.agree(phone.pages[0]))
    assert (response.status_code, "did not get the permission" in response.text) == (200, True)


def test_login_is_waiting_until_its_result(phone, drive, monkeypatch):
    phone.begin()
    states = []
    original = drive._token
    monkeypatch.setattr(drive, "_token", lambda values: (states.append(phone.state()["login"]), original(values))[1])
    phone.browser.get(drive.agree(phone.pages[0]))
    assert states[0]["is_waiting"]


def test_copied_address(phone, drive):
    phone.begin()
    address = drive.agree(phone.pages[0])
    for wrong in ("", "http://127.0.0.1:5001/", address.replace("state=", "state=x"), "http://[", None):
        response = phone.client.post("/api/storage/login/answer", json={"address": wrong})
        assert (response.status_code, response.get_json()["error"]) == (400, str(INVALID_LOGIN))
    response = phone.client.post("/api/storage/login/answer", json={"address": f" {address}\n"})
    assert response.get_json()["login"]["account"] == EMAIL


def test_browser_that_cannot_be_opened(a):
    error = Text("phone.no_browser")

    def fail(_url):
        raise StorageError(error)

    client = create_app(a.settings, a.llm, FakeDictionary(), open_browser=fail).test_client()
    response = client.post("/api/storage/login", json=CLIENT)
    assert (response.status_code, response.get_json()["error"]) == (502, str(error))
    assert not client.get("/api/storage").get_json()["login"]["is_waiting"]
