import pytest

from jl_teacher.files import StoreError
from jl_teacher.repository.sessions import Kind
from jl_teacher.settings_store import (
    FORMAT_VERSION,
    FocusSettings,
    FunctionSettings,
    LearnerSettings,
    LLMSettings,
    SettingsStore,
    SpeechSettings,
    StoredSettings,
)
from jl_teacher.storage.connection import FolderConnection
from tests.errors import raises

LLM = LLMSettings(chat=FunctionSettings(model="m", effort="high"), correction=FunctionSettings(effort=""))
STORED = StoredSettings(provider="openai", providers={"gemini": LLM, "openai": LLMSettings(model="n")})


@pytest.fixture
def store(tmp_path) -> SettingsStore:
    return SettingsStore(tmp_path / "data")


def test_nothing_stored(store):
    assert store.load() == StoredSettings()
    assert not store.path.exists()


def test_round_trip(store):
    store.save(StoredSettings())
    store.save(STORED)
    assert store.load() == STORED
    assert [path.name for path in store.path.parent.iterdir()] == ["settings.json"]


@pytest.mark.parametrize(
    "content",
    [
        "",
        "[]",
        "{}",
        '{"version": 2, "providers": ',
        '{"version": 2, "providers": {"gemini": {"chat": {"model": " "}}}}',
        '{"version": 2, "providers": {"gemini": {"chat": {"effort": "extreme"}}}}',
        '{"version": 7, "focus": {"kinds": ["impression"]}}',
        '{"version": 2, "unknown": 1}',
        '{"version": 2, "provider": "unknown"}',
        '{"version": 2, "providers": {"openai": {"base_url": "http://example.com"}}}',
        b"\xff\xfe",
    ],
)
def test_damaged_file_is_not_overwritten(store, content):
    content = content if isinstance(content, bytes) else content.encode()
    store.path.parent.mkdir()
    store.path.write_bytes(content)
    with raises(StoreError, "file.settings_damaged"):
        store.load()
    with raises(StoreError, "file.settings_damaged"):
        store.save(STORED)
    assert store.path.read_bytes() == content


def test_file_of_a_newer_version_is_not_overwritten(store):
    content = f'{{"version": {FORMAT_VERSION + 1}, "unknown": 1}}'
    store.path.parent.mkdir()
    store.path.write_text(content, encoding="utf-8")
    with raises(StoreError, "file.settings_newer"):
        store.load()
    with raises(StoreError, "file.settings_newer"):
        store.save(STORED)
    assert store.path.read_text(encoding="utf-8") == content


def test_file_of_version_2_is_taken_over(store):
    store.path.parent.mkdir()
    store.path.write_text('{"version": 2, "provider": "openai", "speech": {"service": "off"}}', encoding="utf-8")
    assert store.load() == StoredSettings(provider="openai", speech=SpeechSettings(service="off"))


def test_file_of_version_3_is_taken_over(store):
    store.path.parent.mkdir()
    store.path.write_text('{"version": 3, "provider": "openai"}', encoding="utf-8")
    assert store.load() == StoredSettings(provider="openai", storage=None)


def test_file_of_version_6_gets_the_dictionary(store):
    store.path.parent.mkdir()
    store.path.write_text('{"version": 6, "focus": {"kinds": ["correction"], "points": 5}}', encoding="utf-8")
    assert store.load() == StoredSettings(focus=FocusSettings(kinds=(Kind.CORRECTION, Kind.DICTIONARY), points=5))


def test_file_of_version_8_loses_the_language_of_the_summary(store):
    store.path.parent.mkdir()
    store.path.write_text('{"version": 8, "language": "de", "focus": {"language": "French"}}', encoding="utf-8")
    assert store.load() == StoredSettings(language="de")


def test_goal_of_version_10_becomes_part_of_the_profile(store):
    store.path.parent.mkdir()
    store.path.write_text('{"version": 10, "focus": {"goal": "JLPT N4", "points": 5}}', encoding="utf-8")
    assert store.load() == StoredSettings(learner=LearnerSettings(goal="JLPT N4"), focus=FocusSettings(points=5))


@pytest.mark.parametrize("content", ['{"learner": {"name": "Ana"', '{"learner": {"name": "Ana"}}', '["Ana"]'])
def test_log_of_a_broken_file_contains_no_values(store, caplog, content):
    store.path.parent.mkdir()
    store.path.write_text(content, encoding="utf-8")
    with raises(StoreError, "file.settings_damaged"):
        store.load()
    assert str(store.path) in caplog.text
    assert "Ana" not in caplog.text


def test_log_of_a_damaged_file_contains_no_values(store, caplog):
    store.path.parent.mkdir()
    store.path.write_text(f'{{"version": {FORMAT_VERSION}, "learner": {{"name": "{"Ana" * 20}"}}}}', encoding="utf-8")
    with raises(StoreError, "file.settings_damaged"):
        store.load()
    assert "learner.name" in caplog.text
    assert "Ana" not in caplog.text


def test_language_without_a_file_is_not_used(store):
    store.path.parent.mkdir()
    store.path.write_text(f'{{"version": {FORMAT_VERSION}, "language": "xx", "provider": "openai"}}', encoding="utf-8")
    assert store.load() == StoredSettings(provider="openai")


def test_storage(store):
    settings = StoredSettings(storage=FolderConnection(type="folder", path="/data/shared"))
    store.save(settings)
    assert store.load() == settings


def test_unreadable_file(store):
    store.path.mkdir(parents=True)  # a folder instead of the file
    with raises(StoreError, "file.not_read"):
        store.load()
