"""Rules for every cloud storage, and the special cases of the folder."""

import pytest

from jl_teacher.storage.base import StorageError
from jl_teacher.storage.folder import FolderStorage
from tests.fakes import MemoryStorage

NAME = f"session.kanji-20260101-100000-1.{'0' * 32}.json"


@pytest.fixture(params=["memory", "folder", "google_drive", "webdav"])
def storage(request, tmp_path):
    match request.param:
        case "folder":
            return FolderStorage(tmp_path)
        case "google_drive":
            return request.getfixturevalue("drive_storage")
        case "webdav":
            return request.getfixturevalue("webdav_storage")
    return MemoryStorage()


def test_files(storage):
    assert storage.list() == set()
    data = {NAME: "日本語".encode(), "image.x.0": bytes(range(256)) * 1000, "deleted.x.0": b""}
    for name, content in data.items():
        storage.write(name, content)
    assert storage.list() == set(data)
    assert {name: storage.read(name, 1_000_000) for name in data} == data
    storage.write(NAME, data[NAME])
    storage.delete("deleted.x.0")
    assert storage.list() == {NAME, "image.x.0"}


def test_missing_file(storage):
    assert storage.read(NAME, 100) is None
    storage.delete(NAME)


def test_size_limit(storage):
    storage.write(NAME, b"12345")
    assert storage.read(NAME, 5) == b"12345"
    assert storage.read(NAME, 4) is None


def test_id_belongs_to_the_place(tmp_path):
    assert FolderStorage(tmp_path).id == FolderStorage(tmp_path).id != FolderStorage(tmp_path / "x").id


def test_folder_check(tmp_path, monkeypatch):
    FolderStorage(tmp_path).check()
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(StorageError, match="does not exist"):
        FolderStorage(tmp_path / "missing").check()
    monkeypatch.chdir(tmp_path.parent)
    with pytest.raises(StorageError, match="complete path"):
        FolderStorage(tmp_path.relative_to(tmp_path.parent)).check()
    tmp_path.chmod(0o500)
    with pytest.raises(StorageError, match="cannot write"):
        FolderStorage(tmp_path).check()
    tmp_path.chmod(0o700)


def test_folder_that_disappears_is_an_error(tmp_path):
    storage = FolderStorage(tmp_path / "drive")
    for action in (
        storage.list,
        lambda: storage.read(NAME, 100),
        lambda: storage.write(NAME, b""),
        lambda: storage.delete(NAME),
    ):
        with pytest.raises(StorageError, match="does not exist"):
            action()
    assert not (tmp_path / "drive").exists()


def test_folder_errors(tmp_path):
    storage = FolderStorage(tmp_path)
    (tmp_path / NAME / "x").mkdir(parents=True)
    assert storage.read(NAME, 100) is None
    with pytest.raises(StorageError, match="cannot be written"):
        storage.write(NAME, b"")
    with pytest.raises(StorageError, match="cannot be deleted"):
        storage.delete(NAME)
    assert [path.name for path in tmp_path.iterdir()] == [NAME]  # no temporary file is left
