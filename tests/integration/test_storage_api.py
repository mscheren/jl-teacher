"""Synchronization of two app instances (`a` and `b`) with one shared folder."""

import json
import threading
from contextlib import closing
from dataclasses import replace

import pytest

from jl_teacher import create_app, db
from jl_teacher.db import exclusive
from jl_teacher.services import synchronizer as module
from jl_teacher.storage.base import LoginError, StorageError
from jl_teacher.storage.folder import FolderStorage
from jl_teacher.web.storage import synchronizer
from tests.fakes import JAPANESE_ANSWER, LEARNER_TEXT, FakeDictionary, FakeLLMClient


class Device:
    """An app with its own database."""

    def __init__(self, settings, llm):
        self.settings, self.llm = settings, llm
        self.app = create_app(settings, llm, FakeDictionary())
        self.client = self.app.test_client()

    def add(self, text=LEARNER_TEXT):
        session_id = self.client.post("/api/sessions", json={"kind": "correction"}).get_json()["session"]["id"]
        assert self.client.post(f"/api/sessions/{session_id}/correction", json={"text": text}).status_code == 200
        return session_id

    def ids(self):
        return [item["id"] for item in self.client.get("/api/sessions?kind=correction").get_json()["sessions"]]

    def names(self):
        sessions = self.client.get("/api/sessions?kind=correction").get_json()["sessions"]
        return sorted(item["name"] for item in sessions)

    def rename(self, session_id, name):
        assert self.client.patch(f"/api/sessions/{session_id}", json={"name": name}).status_code == 200

    def connect(self, folder):
        response = self.client.put("/api/storage", json={"type": "folder", "path": str(folder)})
        self.wait()
        return response

    def wait(self):
        """Wait until nothing runs."""
        service = synchronizer(self.app)
        with service._condition:
            assert service._condition.wait_for(
                lambda: service._started == service._finished and service._due is None, 10
            )

    def sync(self, **body):
        assert self.client.post("/api/storage/sync", json=body).status_code == 202
        self.wait()
        return self.state()

    def state(self, since=None):
        return self.client.get("/api/storage" + (f"?since={since}" if since is not None else "")).get_json()


@pytest.fixture(autouse=True)
def no_automatic_start(monkeypatch):
    """Changes only start a synchronization in the tests for that."""
    original = module.Synchronizer.request

    def request(self, delay=0, **values):
        if not delay:
            original(self, delay, **values)

    monkeypatch.setattr(module.Synchronizer, "request", request)
    return lambda: monkeypatch.setattr(module.Synchronizer, "request", original)


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "shared"
    path.mkdir()
    return path


@pytest.fixture
def a(settings, tmp_path):
    return Device(replace(settings, db_path=tmp_path / "a" / "app.db"), FakeLLMClient())


@pytest.fixture
def b(settings, tmp_path):
    return Device(replace(settings, db_path=tmp_path / "b" / "app.db"), FakeLLMClient())


def test_two_devices(a, b, folder):
    a.add()
    b.add()
    state = a.connect(folder).get_json()
    assert (state["connection"], state["types"]) == ({"type": "folder", "path": str(folder)}, ["folder"])
    body = {"type": "folder", "path": str(folder)}
    assert b.client.post("/api/storage/preview", json=body).get_json() == {"here": 1, "storage": 1, "both": 0}
    assert b.state()["connection"] is None  # the preview stores nothing
    b.connect(folder)
    a.sync()
    assert len(a.ids()) == len(b.ids()) == 2
    a.rename(1, "New name")
    a.sync()
    before = b.state()["revision"]
    state = b.sync()
    assert "New name" in b.names()
    assert state["revision"] == before + 1
    assert b.state(since=before)["changed"] == [2]
    assert b.state(since=state["revision"])["changed"] == b.state()["changed"] == []
    assert (state["error"], state["is_running"], state["held"]) == (None, False, 0)
    assert state["synced_at"]


def test_database_is_copied_before_the_first_synchronization(a, folder):
    a.add()
    a.connect(folder)
    a.add()
    backup = a.settings.db_path.with_name("app.db.before-sync.bak")
    with closing(db.connect(backup)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


def test_connection_is_kept_after_a_restart_and_a_change_of_the_settings(a, folder):
    a.connect(folder)
    body = {"provider": "gemini", "llm": {}, "speech": {}, "focus": {}, "reminders": {}}
    assert a.client.put("/api/settings", json=body).status_code == 200
    again = Device(a.settings, a.llm)
    assert again.state()["connection"] == {"type": "folder", "path": str(folder)}
    assert again.state()["synced_at"]
    again.client.post("/api/settings/reset")
    assert again.state()["connection"] is None


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        (None, 400, "complete the fields"),
        ({"type": "folder"}, 400, "complete the fields"),
        ({"type": "folder", "path": " "}, 400, "complete the fields"),
        ({"type": "unknown", "path": "/x"}, 400, "complete the fields"),
        ({"type": "folder", "path": "relative"}, 502, "complete path"),
        ({"type": "folder", "path": "/does/not/exist"}, 502, "does not exist"),
    ],
)
def test_invalid_connection_is_not_stored(a, body, status, message):
    for method, path in (("POST", "/preview"), ("PUT", "")):
        response = a.client.open(f"/api/storage{path}", method=method, json=body)
        assert response.status_code == status
        assert message in response.get_json()["error"]
    assert a.state()["connection"] is None
    assert not a.settings.db_path.with_name("app.db.before-sync.bak").exists()


def test_type_that_the_device_does_not_support(settings, folder):
    client = create_app(replace(settings, storage_types=()), FakeLLMClient()).test_client()
    assert client.put("/api/storage", json={"type": "folder", "path": str(folder)}).status_code == 400
    assert client.get("/api/storage").get_json()["types"] == []


def test_other_devices_have_no_access(a):
    for method, path in (("GET", ""), ("PUT", ""), ("DELETE", ""), ("DELETE", "/files"), ("POST", "/sync")):
        response = a.client.open(f"/api/storage{path}", method=method, environ_base={"REMOTE_ADDR": "192.168.0.7"})
        assert response.status_code == 403


def test_disconnect_keeps_the_files(a, folder):
    a.add()
    a.connect(folder)
    files = sorted(folder.iterdir())
    assert a.client.delete("/api/storage").get_json()["connection"] is None
    a.client.delete("/api/sessions/1")
    assert a.sync()["connection"] is None
    assert sorted(folder.iterdir()) == files


def test_delete_files(a, folder):
    a.add()
    a.connect(folder)
    (folder / "my file.txt").write_text("mine", encoding="utf-8")
    assert a.client.delete("/api/storage/files").get_json()["connection"] is None
    assert [path.name for path in folder.iterdir()] == ["my file.txt"]
    assert len(a.ids()) == 1
    a.connect(folder)
    assert len(a.ids()) == 1
    assert len(list(folder.iterdir())) == 2


def test_failed_deletion_keeps_the_connection(a, folder, monkeypatch):
    a.add()
    a.connect(folder)

    def fail(*_):
        raise StorageError("The storage is full of errors.")

    monkeypatch.setattr(FolderStorage, "delete", fail)
    response = a.client.delete("/api/storage/files")
    assert (response.status_code, response.get_json()["error"]) == (502, "The storage is full of errors.")
    assert a.state()["connection"]


def test_errors_are_shown_until_it_works_again(a, folder, monkeypatch, caplog):
    a.connect(folder)
    with monkeypatch.context() as patch:
        for error, message, needs_login in (
            (StorageError("No network."), "No network.", False),
            (LoginError("Please connect again."), "Please connect again.", True),
            (RuntimeError("secret detail"), module.UNEXPECTED, False),
        ):

            def fail(_, error=error):
                raise error

            patch.setattr(FolderStorage, "list", fail)
            state = a.sync()
            assert (state["error"], state["needs_login"]) == (message, needs_login)
    assert "secret detail" in caplog.text
    assert a.sync()["error"] is None


def test_many_deletions_wait_for_an_answer(a, b, folder):
    for number in range(7):
        a.add(f"{LEARNER_TEXT}{number}")
    a.connect(folder)
    b.connect(folder)
    for session_id in range(1, 7):
        a.client.delete(f"/api/sessions/{session_id}")
    assert a.sync()["held"] == 6
    assert a.client.post("/api/storage/sync", json={"deletions": "all"}).status_code == 400
    assert a.sync(deletions="apply")["held"] == 0
    assert b.sync()["held"] == 6
    assert len(b.ids()) == 7
    assert b.sync(deletions="undo")["held"] == 0
    a.sync()
    assert len(a.ids()) == 7


def test_change_starts_a_synchronization(a, folder, monkeypatch, no_automatic_start):
    a.connect(folder)
    no_automatic_start()
    monkeypatch.setattr("jl_teacher.web.storage.CHANGE_DELAY", 0.05)
    a.ids()
    assert synchronizer(a.app)._due is None  # reading is no change
    a.add()
    a.wait()
    assert any(path.name.startswith("session.") for path in folder.iterdir())


def test_no_second_synchronization_of_a_database(a, folder):
    a.connect(folder)
    a.add()
    with exclusive(a.settings.db_path.with_name("app.db.sync-lock")) as is_free:
        assert is_free
        a.sync()
        assert not list(folder.iterdir())
    a.sync()
    assert len(list(folder.iterdir())) == 1


def test_session_with_a_running_request_is_left_out(a, b, folder, monkeypatch):
    session_id = a.add()
    a.connect(folder)
    b.connect(folder)
    b.rename(1, "Changed on b")
    b.sync()
    a.llm.stream_text = JAPANESE_ANSWER
    is_running, may_end = threading.Event(), threading.Event()
    stream = a.llm.stream

    def slow(*args, **kwargs):
        is_running.set()
        assert may_end.wait(10)
        return stream(*args, **kwargs)

    monkeypatch.setattr(a.llm, "stream", slow)
    answers = []

    def ask():
        response = a.app.test_client().post(f"/api/sessions/{session_id}/messages", data={"content": "Why?"})
        answers.extend(json.loads(line) for line in response.get_data(as_text=True).splitlines())
        response.close()  # as a server does

    thread = threading.Thread(target=ask)
    thread.start()
    assert is_running.wait(10)
    assert a.sync()["waiting"] == 1
    may_end.set()
    thread.join()
    assert answers[-1]["type"] == "done"
    assert a.sync()["waiting"] == 0
    b.sync()
    a.sync()
    assert sorted(a.names()) == sorted(b.names())
    assert len(a.ids()) == 2  # changed on both devices


def test_focus_uses_the_sessions_of_the_other_device(a, b, folder):
    a.connect(folder)
    b.connect(folder)
    a.add()
    a.sync()
    assert b.client.post("/api/focus").get_json()["status"] == "new"
    assert len(b.ids()) == 1


def test_focus_does_not_need_the_storage(a, folder, monkeypatch):
    a.connect(folder)
    a.add()
    folder.rename(folder.with_name("moved"))
    assert a.client.post("/api/focus").get_json()["status"] == "new"
    monkeypatch.setattr(module.Synchronizer, "_run", lambda *_: threading.Event().wait(0.5))
    assert not synchronizer(a.app).run_and_wait(0.01)


def test_failed_synchronization_is_repeated(a, folder, monkeypatch, no_automatic_start):
    a.connect(folder)
    a.add()
    no_automatic_start()
    monkeypatch.setattr(module, "RETRY_DELAY", 0.05)
    moved = folder.rename(folder.with_name("moved"))
    service = synchronizer(a.app)
    assert not service.run_and_wait(10)
    moved.rename(folder)
    with service._condition:
        assert service._condition.wait_for(lambda: service._error is None, 10)
    assert list(folder.iterdir())
