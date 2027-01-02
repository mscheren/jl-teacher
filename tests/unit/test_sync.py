"""Rules of the synchronization, one by one. `a` and `b` are the databases of two devices with one storage."""

import json
from contextlib import closing

import pytest

from jl_teacher import db
from jl_teacher.images import ImageData
from jl_teacher.repository import impressions, messages, renders, sessions
from jl_teacher.repository.document_format import FORMAT
from jl_teacher.repository.documents import all_uids
from jl_teacher.repository.points import set_state
from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.sync_state import get_state, synced_at
from jl_teacher.repository.transfer import export_sessions, import_sessions
from jl_teacher.services.impressions import add_photo, change
from jl_teacher.services.sync import Deletions, sync
from jl_teacher.services.sync_session import SyncResult
from tests.fakes import JPEG, PNG, MemoryStorage

IMAGE = ImageData(PNG, "image/png")
CORRECTION = {"segments": [{"kind": "correct", "text": "昨日"}], "summary": "", "intended_meaning": "昨日"}


@pytest.fixture
def storage():
    return MemoryStorage()


def _device(path):
    db.init_db(path)
    return closing(db.connect(path))


@pytest.fixture
def a(tmp_path):
    with _device(tmp_path / "a.db") as conn:
        yield conn


@pytest.fixture
def b(tmp_path):
    with _device(tmp_path / "b.db") as conn:
        yield conn


def _add(conn, text="Hello", image=None):
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    _write(conn, session_id, text, image)
    return session_id


def _write(conn, session_id, text, image=None, time="2026-01-01 10:00:00"):
    ids = [renders.add_image(conn, session_id, image)] if image else []
    messages.add_message(conn, session_id, "user", text, ids)
    conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (time, session_id))
    conn.commit()


def _delete(conn, session_id=1):
    assert sessions.delete_session(conn, session_id)
    conn.commit()


def _rename(conn, name, session_id=1):
    conn.execute("UPDATE sessions SET name = ?, name_source = 'user' WHERE id = ?", (name, session_id))
    conn.commit()


def _texts(conn):
    """The messages of every session."""
    ids = [row["id"] for row in conn.execute("SELECT id FROM sessions")]
    return sorted([message["content"] for message in messages.list_messages(conn, session_id)] for session_id in ids)


def _names(storage, kind):
    return sorted(name for name in storage.files if name.startswith(kind))


def _counts(result):
    """The counters that are not 0."""
    return {name: value for name, value in vars(result).items() if value and name != "changed"}


@pytest.fixture
def synced(a, b, storage):
    """Both devices have the session 1 with an image."""
    _add(a, image=IMAGE)
    sync(a, storage)
    sync(b, storage)
    return storage


def test_new_session_reaches_the_other_device(a, b, storage):
    session_id = _add(a, image=IMAGE)
    assert _counts(sync(a, storage)) == {"uploaded": 1}
    result = sync(b, storage)
    assert result == SyncResult(downloaded=1, changed={1})
    assert _texts(b) == [["Hello"]]
    image_id = messages.list_messages(b, 1)[0]["image_ids"][0]
    assert renders.get_image(b, 1, image_id) == IMAGE
    assert all_uids(a) == all_uids(b)
    assert session_id == 1
    assert synced_at(a, storage.id) and synced_at(a, "other") is None


def test_nothing_is_read_or_written_without_a_change(a, b, synced, monkeypatch):
    def fail(*_):
        raise AssertionError

    for name in ("read", "write", "delete"):
        monkeypatch.setattr(MemoryStorage, name, fail)
    assert sync(a, synced) == sync(b, synced) == SyncResult()


def test_change_replaces_the_version(a, b, synced):
    _write(b, 1, "Next")
    assert _counts(sync(b, synced)) == {"uploaded": 1}
    assert len(_names(synced, "session")) == 1
    assert _counts(sync(a, synced)) == {"downloaded": 1}
    assert _texts(a) == [["Hello", "Next"]]


def test_name_that_is_changed_back(a, b, synced):
    for name in ("x", "y", "x"):
        _rename(a, name)
        sync(a, synced)
        sync(b, synced)
        assert sessions.get_session(b, 1)["name"] == name
    assert len(all_uids(a)) == 1


def test_unreadable_version_waits(a, b, storage, monkeypatch):
    _add(a)
    sync(a, storage)
    with monkeypatch.context() as patch:
        patch.setattr(storage, "read", lambda *_: None)
        assert _counts(sync(b, storage)) == {"waiting": 1}
    assert _counts(sync(b, storage)) == {"downloaded": 1}


def test_deleted_session_is_deleted_everywhere(a, b, synced):
    _delete(b)
    assert _counts(sync(b, synced)) == {"deleted": 1}
    assert _names(synced, "session") == []
    assert sync(a, synced) == SyncResult(deleted=1, changed={1})
    assert _texts(a) == []
    assert sync(a, synced) == sync(b, synced) == SyncResult()


def test_deletion_applies_to_older_versions(a, b, synced):
    """The device a was not used while the session was changed and deleted."""
    for text in ("Two", "Three"):
        _write(b, 1, text)
        sync(b, synced)
    _delete(b)
    sync(b, synced)
    assert _counts(sync(a, synced)) == {"deleted": 1}
    assert _texts(a) == []


def test_changed_session_survives_a_deletion(a, b, synced):
    _write(a, 1, "Changed")
    _delete(b)
    sync(b, synced)
    sync(a, synced)
    sync(b, synced)
    assert _texts(a) == _texts(b) == [["Hello", "Changed"]]


def test_session_that_was_changed_elsewhere_comes_back(a, b, synced):
    _write(a, 1, "Changed")
    sync(a, synced)
    _delete(b)
    assert _counts(sync(b, synced)) == {"downloaded": 1}
    assert _texts(b) == [["Hello", "Changed"]]


def test_missing_files_are_no_deletion(a, b, synced):
    synced.files.clear()
    assert _counts(sync(a, synced)) == {"uploaded": 1}
    assert _texts(a) == [["Hello"]]
    assert len(_names(synced, "session")) == len(_names(synced, "image")) == 1
    assert sync(b, synced) == SyncResult()


def test_conflict_keeps_both_versions(a, b, synced):
    _write(a, 1, "From a", ImageData(JPEG, "image/jpeg"), time="2026-01-02 10:00:00")
    _write(b, 1, "From b", time="2026-01-03 10:00:00")
    sync(a, synced)
    assert _counts(sync(b, synced)) == {"uploaded": 1, "copies": 1, "downloaded": 1}
    sync(a, synced)
    assert _texts(a) == _texts(b) == [["Hello", "From a"], ["Hello", "From b"]]
    assert messages.list_messages(a, 1)[-1]["content"] == "From b"  # the newer one keeps the session
    assert all_uids(a) == all_uids(b)
    assert sync(a, synced) == sync(b, synced) == SyncResult()


def test_same_change_on_two_devices_is_no_conflict(a, b, synced):
    for conn in (a, b):
        _rename(conn, "Same")
        assert "copies" not in _counts(sync(conn, synced))
    assert len(all_uids(a)) == 1


class _Interfering(MemoryStorage):
    """Calls `action` once, before the first file of a kind is read or written."""

    def __init__(self, files, kind, action):
        super().__init__(files)
        self._kind, self._action = kind, action

    def _check(self, name):
        if self._action and name.startswith(self._kind):
            action, self._action = self._action, None
            action()

    def read(self, name, max_bytes):
        self._check(name)
        return super().read(name, max_bytes)

    def write(self, name, data):
        self._check(name)
        super().write(name, data)


def test_change_during_a_download_is_kept(a, b, synced):
    _write(a, 1, "From a", ImageData(JPEG, "image/jpeg"))
    sync(a, synced)
    storage = _Interfering(synced.files, "image", lambda: _write(b, 1, "Typed now"))
    assert _counts(sync(b, storage)) == {"waiting": 1}
    assert _texts(b) == [["Hello", "Typed now"]]
    sync(b, synced)
    sync(a, synced)
    assert _texts(a) == _texts(b) == [["Hello", "From a"], ["Hello", "Typed now"]]


def test_deletion_during_an_upload(a, storage):
    session_id = _add(a, image=IMAGE)
    assert _counts(sync(a, _Interfering(storage.files, "session", lambda: _delete(a, session_id)))) == {"uploaded": 1}
    assert _counts(sync(a, storage)) == {"deleted": 1}
    assert _names(storage, "session") == []


def test_session_with_a_running_request_is_left_out(a, b, synced):
    _write(a, 1, "Next")
    assert _counts(sync(a, synced, is_busy=lambda session_id: session_id == 1)) == {"waiting": 1}
    sync(a, synced)
    busy = iter([False, False, True])  # the request starts during the download
    assert _counts(sync(b, synced, is_busy=lambda _: next(busy))) == {"waiting": 1}
    assert _texts(b) == [["Hello"]]


def test_missing_image_is_uploaded_again(a, b, storage):
    _add(a, image=IMAGE)
    sync(a, storage)
    name = _names(storage, "image")[0]
    for damaged in (None, b"", PNG + b"x"):
        storage.files.pop(name, None)
        if damaged is not None:
            storage.files[name] = damaged
        assert _counts(sync(b, storage)) == {"waiting": 1}
        assert _texts(b) == []
    del storage.files[name]
    assert sync(a, storage) == SyncResult()
    assert storage.files[name] == PNG
    assert _counts(sync(b, storage)) == {"downloaded": 1}


def test_images_of_deleted_sessions_are_deleted_after_a_day(a, synced):
    _delete(a)
    sync(a, synced)
    sync(a, synced)
    assert len(_names(synced, "image")) == 1
    a.execute("UPDATE sync_orphans SET found_at = datetime(found_at, '-2 days')")
    a.commit()
    sync(a, synced)
    assert _names(synced, "image") == []


@pytest.mark.parametrize("content", [b"", b"{}", b'{"format": 1}'])
def test_damaged_document_is_ignored(a, b, synced, content):
    uid = next(iter(all_uids(a)))
    synced.files[f"session.{uid}.{'0' * 32}.json"] = content
    _write(a, 1, "Next")
    assert _counts(sync(a, synced)) == {"uploaded": 1}
    assert _counts(sync(b, synced)) == {"downloaded": 1}
    synced.files[f"session.other.{'0' * 32}.json"] = content
    assert _counts(sync(b, synced)) == {"damaged": 1}


def test_document_of_another_session_is_damaged(a, b, synced):
    (name,) = _names(synced, "session")
    synced.files[f"session.other.{'0' * 32}.json"] = synced.files[name]
    assert _counts(sync(b, synced)) == {"damaged": 1}


def test_newer_format_is_not_touched(a, synced):
    (name,) = _names(synced, "session")
    newer = name.replace(name.split(".")[2], "0" * 32)
    del synced.files[name]
    synced.files[newer] = json.dumps({"format": FORMAT + 1}).encode()
    _write(a, 1, "Next")
    before = dict(synced.files)
    assert _counts(sync(a, synced)) == {"newer": 1}
    assert synced.files == before
    assert _texts(a) == [["Hello", "Next"]]


def test_session_that_cannot_be_read_does_not_stop_the_others(a, b, storage):
    broken = sessions.create_session(a, Kind.CORRECTION)
    a.execute("INSERT INTO corrections (session_id, text, result) VALUES (?, 'x', '{}')", (broken,))
    _add(a)
    assert _counts(sync(a, storage)) == {"uploaded": 1, "damaged": 1}
    assert _counts(sync(b, storage)) == {"downloaded": 1}


@pytest.mark.parametrize(
    "result",
    [
        "{",
        "[" * 100_000,
        json.dumps(CORRECTION | {"summary": "\ud83d"}),
    ],
    ids=["no JSON", "nested too deeply", "half a character"],
)
def test_unreadable_result_does_not_stop_the_others(a, b, synced, result):
    sync(b, synced)
    broken = sessions.create_session(a, Kind.CORRECTION)
    a.execute("INSERT INTO corrections (session_id, text, result) VALUES (?, 'x', ?)", (broken, result))
    _write(a, 1, "Next")
    assert _counts(sync(a, synced)) == {"uploaded": 1, "damaged": 1}
    assert _counts(sync(b, synced)) == {"downloaded": 1}


def test_synchronized_session_that_becomes_unreadable_is_kept_everywhere(a, b, storage):
    session_id = sessions.create_session(a, Kind.CORRECTION)
    a.execute(
        "INSERT INTO corrections (session_id, text, result) VALUES (?, 'x', ?)", (session_id, json.dumps(CORRECTION))
    )
    a.commit()
    sync(a, storage)
    sync(b, storage)
    before = dict(storage.files)
    a.execute("UPDATE corrections SET result = '{'")
    a.commit()
    assert _counts(sync(a, storage)) == {"damaged": 1}
    assert storage.files == before
    assert len(all_uids(a)) == 1
    assert _counts(sync(b, storage)) == {}


def test_photo_with_unreadable_result_does_not_stop_the_others(a, storage):
    session_id = add_photo(a, IMAGE, "")
    a.execute("UPDATE renders SET result = '{' WHERE session_id = ?", (session_id,))
    _add(a)
    assert _counts(sync(a, storage)) == {"uploaded": 1, "damaged": 1}


def test_other_files_are_ignored(a, storage):
    storage.files = {
        "desktop.ini": b"",
        "session.x.y.json": b"",
        f"session.x.{'0' * 31}.json": b"",
        f"session.x.{'0' * 32} (1).json": b"",
        f"session.x.{'0' * 32}": b"",
        f"image.../x.{'0' * 64}": b"",
    }
    before = dict(storage.files)
    assert sync(a, storage) == SyncResult()
    assert storage.files == before


def test_damaged_marker_only_applies_to_its_version(a, b, synced):
    _write(b, 1, "Next")
    sync(b, synced)
    _delete(b)
    sync(b, synced)
    (marker,) = _names(synced, "deleted")
    synced.files[marker] = b'["../x"]'
    assert _counts(sync(a, synced)) == {"uploaded": 1}


class _Other(MemoryStorage):
    id = "other"


def test_other_storage_deletes_nothing(a, b, synced):
    other = _Other()
    _add(a, "Second")
    assert _counts(sync(a, other)) == {"uploaded": 2}
    _delete(a)
    assert get_state(a, next(iter(all_uids(b))))
    assert _counts(sync(a, synced)) == {"uploaded": 1, "downloaded": 1}
    assert _texts(a) == [["Hello"], ["Second"]]


def test_reconnected_device_makes_no_copies(a, b, synced):
    _write(b, 1, "Next")
    sync(b, synced)
    sync(b, _Other())
    assert sync(b, synced) == SyncResult()
    assert len(_names(synced, "session")) == 1


def test_imported_backup_of_a_deleted_session_stays(a, b, synced, tmp_path):
    export_sessions(tmp_path / "a.db", tmp_path / "export.db")
    _delete(a)
    sync(a, synced)
    sync(b, synced)
    import_sessions(tmp_path / "a.db", tmp_path / "export.db")
    for conn in (a, b, a, b):
        sync(conn, synced)
    assert _texts(a) == _texts(b) == [["Hello"]]


@pytest.fixture
def many(a, b, storage):
    """10 sessions on both devices, 6 of them were deleted on b."""
    for number in range(10):
        _add(a, str(number))
    sync(a, storage)
    sync(b, storage)
    for session_id in range(1, 7):
        _delete(b, session_id)
    return storage


def test_many_deletions_need_consent(a, b, many):
    _write(b, 7, "Next")
    assert _counts(sync(b, many)) == {"held": 6, "uploaded": 1}
    assert len(_names(many, "session")) == 10
    assert _counts(sync(b, many, Deletions.APPLY)) == {"deleted": 6}
    assert _counts(sync(a, many)) == {"held": 6, "downloaded": 1}
    assert len(all_uids(a)) == 10
    assert _counts(sync(a, many, Deletions.APPLY)) == {"deleted": 6}
    assert _texts(a) == _texts(b)


def test_many_deletions_here_can_be_undone(a, b, many):
    assert _counts(sync(b, many, Deletions.UNDO)) == {"downloaded": 6}
    assert len(all_uids(b)) == 10
    assert sync(a, many) == SyncResult()


def test_many_deletions_elsewhere_can_be_undone(a, b, many):
    sync(b, many, Deletions.APPLY)
    assert _counts(sync(a, many, Deletions.UNDO)) == {"uploaded": 6}
    assert _counts(sync(b, many)) == {"downloaded": 6}
    assert _texts(a) == _texts(b)


@pytest.mark.parametrize(("deleted", "held"), [(5, 0), (6, 0), (7, 7)])
def test_limit_for_deletions(a, storage, deleted, held):
    """30 sessions: 20 % are 6. Assessed points do not count."""
    for number in range(30):
        _add(a, str(number))
    for number in range(20):
        set_state(
            a, f"{number:032x}", {"topic": "に", "reason": "", "example": "", "exercise": "", "sessions": []}, "known"
        )
    a.commit()
    sync(a, storage)
    for session_id in range(1, deleted + 1):
        _delete(a, session_id)
    result = sync(a, storage)
    assert (result.held, result.deleted) == (held, deleted - held)


def test_photo_is_synchronized_after_it_was_read(a, b, storage):
    session_id = add_photo(a, IMAGE, "poster")
    a.commit()
    assert sync(a, storage).waiting == 1
    assert not all_uids(b) and sync(b, storage).downloaded == 0
    image_id = renders.get_render(a, session_id)["image_id"]
    renders.set_render(a, session_id, image_id, {"status": "read", "content": "駅のポスターです。"})
    a.commit()
    assert sync(a, storage).uploaded == 1
    assert sync(b, storage).downloaded == 1
    copy = b.execute("SELECT id FROM sessions").fetchone()["id"]
    assert impressions.get_impression(b, copy) == impressions.get_impression(a, session_id)
    impression = impressions.get_impression(b, copy)
    assert impression
    change(b, copy, impression, "駅", None)
    b.commit()
    sync(b, storage)
    sync(a, storage)
    assert impressions.get_impression(a, session_id)["text"] == "駅"
