"""The Android entry point, run on the desktop: real server on a free port, no external requests."""

import os
import socket

import httpx2
import pytest

from jl_teacher import mobile
from jl_teacher.config import ConfigError
from jl_teacher.web.common import ACCESS_COOKIE


@pytest.fixture
def ca_bundle(tmp_path, monkeypatch) -> str:
    monkeypatch.setenv("SSL_CERT_FILE", "")  # restored after the test
    path = tmp_path / "cacert.pem"
    path.write_text("", encoding="utf-8")
    return str(path)


@pytest.fixture
def start(tmp_path, ca_bundle, monkeypatch):
    # the clients would load the (empty) CA bundle when they are created
    monkeypatch.setattr("jl_teacher.GeminiClient", lambda settings: settings)
    monkeypatch.setattr("jl_teacher.JotobaClient", lambda settings: settings)
    monkeypatch.setattr("jl_teacher.GeminiTranscriber", lambda settings: settings)
    yield lambda **kwargs: mobile.start("key", str(tmp_path), ca_bundle, **kwargs)
    mobile.stop()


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


def test_start_without_a_key(tmp_path, start, ca_bundle):
    info = mobile.start("", str(tmp_path), ca_bundle)
    assert _get(info, token=info["token"]) == 200


def test_start_twice_returns_the_running_server(start):
    assert start() == start()


def test_stop_and_restart_with_new_token(start):
    first = start()
    mobile.stop()
    with pytest.raises(httpx2.ConnectError):
        _get(first)
    second = start(options={"REASONING_EFFORT_CHAT": "high"})
    assert second["token"] != first["token"]


def test_port_is_kept_over_restarts(start):
    first = start()
    assert first["port"] == mobile.PREFERRED_PORT
    assert _get(first, token=first["token"]) == 200  # a used connection must not block the port
    mobile.stop()
    assert start()["port"] == mobile.PREFERRED_PORT


def test_other_port_if_the_preferred_one_is_taken(start):
    with socket.socket() as other:
        other.bind(("127.0.0.1", mobile.PREFERRED_PORT))
        other.listen()
        info = start()
        assert info["port"] != mobile.PREFERRED_PORT
        assert _get(info, token=info["token"]) == 200


def test_no_free_port(monkeypatch):
    monkeypatch.setattr(mobile, "HOST", "192.0.2.1")  # not an address of this machine
    with pytest.raises(OSError, match="No free port"):
        mobile._listen()


def test_page_links_the_settings_of_the_app(start):
    info = start()
    cookies = {ACCESS_COOKIE: str(info["token"])}
    with httpx2.Client(cookies=cookies, trust_env=False, verify=False) as client:  # noqa: S501 - plain http
        assert f'href="{mobile.SETTINGS_URL}"' in client.get(f"http://127.0.0.1:{info['port']}/").text


def test_stop_without_server_does_nothing():
    mobile.stop()


@pytest.mark.parametrize("options", [{"MAX_UPLOAD_MB": "x"}, {"REASONING_EFFORT_CHAT": "extreme"}])
def test_invalid_options(start, options):
    with pytest.raises(ConfigError):
        start(options=options)


def test_missing_ca_bundle(tmp_path):
    with pytest.raises(ConfigError, match="CA bundle"):
        mobile.start("key", str(tmp_path), str(tmp_path / "missing.pem"))
