import pytest

from jl_teacher.files import StoreError
from jl_teacher.settings_store import FORMAT_VERSION, FunctionSettings, LLMSettings, SettingsStore, StoredSettings

STORED = StoredSettings(
    llm=LLMSettings(chat=FunctionSettings(model="m", effort="high"), correction=FunctionSettings(effort=""))
)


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
        '{"version": 1, "unknown": 1}',
        '{"version": 1, "llm": {"chat": {"model": " "}}}',
        '{"version": 1, "llm": {"chat": {"effort": "extreme"}}}',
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


def test_unreadable_file(store):
    store.path.mkdir(parents=True)  # a folder instead of the file
    with pytest.raises(StoreError, match="cannot be read"):
        store.load()
