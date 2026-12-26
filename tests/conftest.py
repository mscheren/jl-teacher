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
from tests.fakes import FakeDictionary, FakeLLMClient, FakeSynthesizer, FakeTranscriber

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_api_key="test-key",
        speech_api_key="test-key",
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
