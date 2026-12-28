import logging
import os
import stat
import traceback

import pytest

from jl_teacher.files import StoreError
from jl_teacher.secret_store import FILE_NAME, FileSecretStore
from tests.errors import raises


@pytest.fixture
def store(tmp_path) -> FileSecretStore:
    return FileSecretStore(tmp_path)


def test_round_trip(store, tmp_path):
    assert store.get("a") is None
    store.set("a", "1")
    store.set("b", "鍵")
    store.set("a", "2")
    assert (store.get("a"), store.get("b")) == ("2", "鍵")
    store.delete("a")
    store.delete("missing")
    assert (store.get("a"), FileSecretStore(tmp_path).get("b")) == (None, "鍵")


@pytest.mark.skipif(os.name == "nt", reason="Windows has no file modes")
def test_only_the_owner_can_read_the_file(store, tmp_path):
    path = tmp_path / FILE_NAME
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o644)
    store.set("a", "1")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("content", ['{"a": "hidden-value"', '["hidden-value"]', '{"a": {"b": "hidden-value"}}'])
def test_damaged_file_is_not_overwritten_and_not_quoted(store, tmp_path, content):
    path = tmp_path / FILE_NAME
    path.write_text(content, encoding="utf-8")
    for call in (lambda: store.get("a"), lambda: store.set("a", "1"), lambda: store.delete("a")):
        with raises(StoreError, "file.keys_damaged") as error:
            call()
        assert "hidden-value" not in "".join(traceback.format_exception(error.value))
    assert path.read_text(encoding="utf-8") == content


def test_failed_write_keeps_the_old_file(store, tmp_path, monkeypatch, caplog):
    store.set("a", "old-value")

    def fail(_descriptor):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", fail)
    with (
        caplog.at_level(logging.DEBUG),
        raises(StoreError, "file.not_written", reason="No space left on device") as error,
    ):
        store.set("a", "new-value")
    assert store.get("a") == "old-value"
    assert [path.name for path in tmp_path.iterdir()] == [FILE_NAME]
    assert "new-value" not in str(error.value) + caplog.text + repr(store)
