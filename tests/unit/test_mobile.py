"""The Android entry point, run on the desktop: real server on a free port, no external requests."""

import os
import socket

import httpx2
import pytest

from jl_teacher import mobile
from jl_teacher.config import ConfigError
from jl_teacher.settings_store import SettingsStore, StoredSettings
from jl_teacher.shell import open_browser
from jl_teacher.storage.base import StorageError
from jl_teacher.web.common import RUNTIME_KEY
from jl_teacher.web.responses import ACCESS_COOKIE
from tests.errors import raises
from tests.fake_drive import CLIENT_ID, CLIENT_SECRET
from tests.fakes import FakeShell


@pytest.fixture
def ca_bundle(tmp_path, monkeypatch) -> str:
    monkeypatch.setenv("SSL_CERT_FILE", "")  # restored after the test
    path = tmp_path / "cacert.pem"
    path.write_text("", encoding="utf-8")
    return str(path)


@pytest.fixture
def shell() -> FakeShell:
    return FakeShell()


@pytest.fixture
def start(tmp_path, ca_bundle, shell, monkeypatch):
    # the clients would load the (empty) CA bundle when they are created
    monkeypatch.setattr("jl_teacher.OpenAICompatibleClient", lambda endpoint, memory: endpoint)
    monkeypatch.setattr("jl_teacher.JotobaClient", lambda settings: settings)
    monkeypatch.setattr("jl_teacher.create_transcriber", lambda settings: settings)
    yield lambda: mobile.start(str(tmp_path), ca_bundle, shell)
    mobile.stop()


@pytest.fixture
def port(monkeypatch) -> int:
    """A preferred port that is free on this computer."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        number = probe.getsockname()[1]
    monkeypatch.setattr(mobile, "PREFERRED_PORT", number)
    return number


def _get(info, path="/api/sessions?kind=kanji", token=None) -> int:
    cookies = {ACCESS_COOKIE: token} if token is not None else {}
    with httpx2.Client(cookies=cookies, trust_env=False, verify=False) as client:  # noqa: S501 - plain http
        return client.get(f"http://127.0.0.1:{info['port']}{path}").status_code


def test_start_serves_the_app_only_with_token(start, tmp_path, ca_bundle):
    info = start()
    assert _get(info, token=info["token"]) == 200
    assert _get(info, "/static/app.css", token=info["token"]) == 200
    assert _get(info) == 403
    assert _get(info, "/static/app.css", token="wrong") == 403  # noqa: S106 - not a secret
    assert (tmp_path / "app.db").is_file()
    assert os.environ["SSL_CERT_FILE"] == ca_bundle


@pytest.mark.parametrize(("phone", "page"), [("de", "de"), ("nl", "en")])
def test_interface_has_the_language_of_the_phone(start, shell, phone, page):
    shell.phone_language = phone
    info = start()
    with httpx2.Client(cookies={ACCESS_COOKIE: str(info["token"])}, trust_env=False, verify=False) as client:  # noqa: S501 - plain http
        assert f'<html lang="{page}"' in client.get(f"http://127.0.0.1:{info['port']}/").text


def test_page_shows_the_version_of_the_installed_app(start, shell):
    info = start()
    with httpx2.Client(cookies={ACCESS_COOKIE: str(info["token"])}, trust_env=False, verify=False) as client:  # noqa: S501 - plain http
        assert f">v{shell.version()}<" in client.get(f"http://127.0.0.1:{info['port']}/").text


def test_chosen_language_replaces_the_one_of_the_phone(start, shell, tmp_path):
    SettingsStore(tmp_path).save(StoredSettings(language="en"))
    shell.phone_language = "de"
    start()
    assert mobile._state["server"].app.extensions[RUNTIME_KEY].current().settings.language == "en"  # noqa: SLF001


def test_key_from_the_page_is_stored_in_the_vault(start, shell, tmp_path):
    info = start()
    cookies = {ACCESS_COOKIE: str(info["token"])}
    url = f"http://127.0.0.1:{info['port']}"
    with httpx2.Client(base_url=url, cookies=cookies, trust_env=False, verify=False) as client:  # noqa: S501 - plain http
        assert "data-needs-setup" in client.get("/").text
        body = {
            "language": None,
            "level": "N4",
            "provider": "gemini",
            "llm": {"model": "m"},
            "speech": {},
            "focus": {},
            "learner": {},
            "reminders": {},
            "api_key": "new-key",
        }
        state = client.put("/api/settings", json=body).json()["providers"]["gemini"]
        assert (state["key_source"], state["llm"]["model"]) == ("ui", "m")
        assert "data-needs-setup" not in client.get("/").text
    assert list(shell.vault.values.values()) == ["new-key"]
    assert (tmp_path / "settings.json").is_file()
    assert not (tmp_path / "secrets.json").exists()


def test_start_twice_returns_the_running_server(start):
    assert start() == start()


def test_stop_and_restart_with_new_token(start):
    first = start()
    mobile.stop()
    with pytest.raises(httpx2.ConnectError):
        _get(first)
    second = start()
    assert second["token"] != first["token"]


def test_port_is_kept_over_restarts(start, port):
    first = start()
    assert first["port"] == port
    assert _get(first, token=first["token"]) == 200  # a used connection must not block the port
    mobile.stop()
    assert start()["port"] == port


def test_other_port_if_the_preferred_one_is_taken(start, port):
    with socket.socket() as other:
        other.bind(("127.0.0.1", port))
        other.listen()
        info = start()
        assert info["port"] != port
        assert _get(info, token=info["token"]) == 200


def test_no_free_port(monkeypatch):
    monkeypatch.setattr(mobile, "HOST", "192.0.2.1")  # not an address of this machine
    with pytest.raises(OSError, match="No free port"):
        mobile._listen()


def test_stop_without_server_does_nothing():
    mobile.stop()


def test_missing_ca_bundle(tmp_path, shell):
    with pytest.raises(ConfigError, match="CA bundle"):
        mobile.start(str(tmp_path), str(tmp_path / "missing.pem"), shell)


def test_storages_of_the_phone(start, shell, tmp_path, ca_bundle, drive):
    paths = str(tmp_path), ca_bundle, shell
    assert not mobile.has_storage(*paths)
    info = start()
    assert not mobile.has_storage(*paths)
    assert mobile.synchronize(*paths)  # nothing to do
    client = {"type": "google_drive", "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
    cookies = {ACCESS_COOKIE: str(info["token"])}
    url = f"http://127.0.0.1:{info['port']}/api/storage"
    with httpx2.Client(cookies=cookies, trust_env=False, verify=False) as page:  # noqa: S501 - plain http
        assert page.get(url).json()["types"] == ["google_drive", "webdav"]
        page.post(f"{url}/login", json=client)
        assert _get(info, drive.agree(shell.pages[0]).split(str(info["port"]))[1]) == 200
        assert page.post(f"{url}/login/complete").status_code == 204
        assert page.put(url, json={"type": "google_drive"}).status_code == 200
    assert len(shell.vault.values) == 2
    assert mobile.has_storage(*paths)
    assert mobile.synchronize(*paths)
    mobile.stop()
    assert not mobile.has_storage(*paths)
    drive.failures.append(httpx2.ConnectError("no network"))
    assert not mobile.synchronize(*paths)
    drive.revoke()
    assert mobile.synchronize(*paths)  # a repetition cannot help


def test_browser_error_does_not_show_the_address(caplog, shell, monkeypatch):
    def fail(url):
        raise RuntimeError(f"ActivityNotFoundException {url}")

    monkeypatch.setattr(shell, "browse", fail)
    with raises(StorageError, "phone.no_browser"):
        open_browser(shell, "https://accounts.google.com/?state=s1")
    assert "s1" not in caplog.text
