"""Shared fixtures: settings with a temporary database, fake clients, Flask test client, open connection."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from jl_teacher import create_app
from jl_teacher.config import Settings
from jl_teacher.db import connect, init_db
from jl_teacher.storage import http
from jl_teacher.storage.connection import DriveConnection, WebDavConnection
from jl_teacher.storage.factory import open_storage
from jl_teacher.storage.oauth import client_secret_name, refresh_token_name
from jl_teacher.storage.webdav import password_name
from tests.fake_drive import CLIENT_ID, CLIENT_SECRET, EMAIL, FakeDrive
from tests.fake_webdav import PASSWORD, URL, USER, FakeWebDav
from tests.fakes import FakeDictionary, FakeLLMClient, FakeSynthesizer, FakeTranscriber

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def settings(tmp_path: Path, request: pytest.FixtureRequest) -> Settings:
    """The level of the learner is N2, or the one of the marker `level`."""
    marker = request.node.get_closest_marker("level")
    return Settings(
        level=marker.args[0] if marker else "N2",
        llm_api_key="test-key",
        speech_api_key="test-key",
        version="1.2.3",
        db_path=tmp_path / "app.db",
        max_upload_mb=1,
        max_recording_mb=1,
        chat_history_limit=4,
    )


@pytest.fixture
def llm() -> FakeLLMClient:
    return FakeLLMClient()


@pytest.fixture
def dictionary() -> FakeDictionary:
    return FakeDictionary()


@pytest.fixture
def synthesizer() -> FakeSynthesizer:
    return FakeSynthesizer()


@pytest.fixture
def transcriber() -> FakeTranscriber:
    return FakeTranscriber()


@pytest.fixture
def conn(settings: Settings) -> Iterator[sqlite3.Connection]:
    init_db(settings.db_path)
    connection = connect(settings.db_path)
    yield connection
    connection.close()


@pytest.fixture
def app(
    settings: Settings,
    llm: FakeLLMClient,
    dictionary: FakeDictionary,
    synthesizer: FakeSynthesizer,
    transcriber: FakeTranscriber,
) -> Flask:
    """The app with the fake clients. Tests change the behaviour of the fakes through their fixtures."""
    return create_app(settings, llm, dictionary, synthesizer, transcriber)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture
def drive(monkeypatch: pytest.MonkeyPatch) -> FakeDrive:
    """A simulated Google Drive, which gets all requests of the storages."""
    fake = FakeDrive()
    monkeypatch.setattr(http, "http_client", fake.client)
    return fake


@pytest.fixture
def drive_secrets(drive: FakeDrive) -> dict[str, str]:
    """The secrets of a login."""
    drive.refresh_tokens.add("refresh-0")
    return {client_secret_name(CLIENT_ID): CLIENT_SECRET, refresh_token_name(CLIENT_ID): "refresh-0"}


@pytest.fixture
def open_drive(drive: FakeDrive, drive_secrets: dict[str, str]):
    """Opens the storage like another device with the same login."""
    connection = DriveConnection(type="google_drive", client_id=CLIENT_ID, account_id=drive.account, email=EMAIL)
    return lambda get_secret=drive_secrets.get: open_storage(connection, get_secret)


@pytest.fixture
def drive_storage(open_drive):
    return open_drive()


@pytest.fixture
def webdav_server(monkeypatch: pytest.MonkeyPatch) -> FakeWebDav:
    """A simulated WebDAV server, which gets all requests of the storages."""
    fake = FakeWebDav()
    monkeypatch.setattr(http, "http_client", fake.client)
    return fake


@pytest.fixture
def webdav_storage(webdav_server: FakeWebDav):
    connection = WebDavConnection(type="webdav", url=URL, user=USER)
    return open_storage(connection, {password_name(connection): PASSWORD}.get)
