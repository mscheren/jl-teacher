import pytest

from jl_teacher.files import StoreError
from jl_teacher.repository.sessions import Kind
from jl_teacher.settings_store import (
    FORMAT_VERSION,
    FocusSettings,
    FunctionSettings,
    LLMSettings,
    SettingsStore,
    SpeechSettings,
    StoredSettings,
)
from jl_teacher.storage.connection import FolderConnection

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
        '{"version": 1, "llm": ',
        '{"version": 1, "llm": {"chat": {"model": " "}}}',
        '{"version": 1, "llm": {"chat": {"effort": "extreme"}}}',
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
    with pytest.raises(StoreError, match="damaged"):
        store.load()
    with pytest.raises(StoreError, match="damaged"):
        store.save(STORED)
    assert store.path.read_bytes() == content


def test_file_of_a_newer_version_is_not_overwritten(store):
    content = f'{{"version": {FORMAT_VERSION + 1}, "unknown": 1}}'
    store.path.parent.mkdir()
    store.path.write_text(content, encoding="utf-8")
    with pytest.raises(StoreError, match="newer version"):
        store.load()
    with pytest.raises(StoreError, match="newer version"):
        store.save(STORED)
    assert store.path.read_text(encoding="utf-8") == content


@pytest.mark.parametrize(
    ("content", "providers"),
    [
        ('{"version": 1}', {}),
        ('{"version": 1, "llm": null}', {}),
        (
            '{"version": 1, "llm": {"chat": {"model": "m", "effort": "high"}, "correction": {"effort": ""}}}',
            {"gemini": LLM},
        ),
    ],
)
def test_file_of_version_1_is_taken_over(store, content, providers):
    store.path.parent.mkdir()
    store.path.write_text(content, encoding="utf-8")
    assert store.load() == StoredSettings(providers=providers)
    store.save(store.load())
    assert store.load() == StoredSettings(providers=providers)
    assert f'"version": {FORMAT_VERSION}' in store.path.read_text(encoding="utf-8")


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


def test_storage(store):
    settings = StoredSettings(storage=FolderConnection(type="folder", path="/data/shared"))
    store.save(settings)
    assert store.load() == settings


def test_unreadable_file(store):
    store.path.mkdir(parents=True)  # a folder instead of the file
    with pytest.raises(StoreError, match="cannot be read"):
        store.load()
