"""Random changes on several devices that synchronize with one storage, with fixed seeds.

Every access to the storage can fail, or the user or another device does something in the meantime. In the end all
devices must have the same sessions, and nothing may be lost that no user deleted.
"""

import random
from contextlib import closing

import pytest

from jl_teacher import db
from jl_teacher.catalogue import Text
from jl_teacher.images import ImageData
from jl_teacher.repository import messages, renders, sessions
from jl_teacher.repository.documents import all_uids, find_session, read_document
from jl_teacher.repository.points import point_states, set_state
from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.sync_state import drop_state, state_uids
from jl_teacher.services.sync import Deletions, sync
from jl_teacher.storage.base import StorageError
from tests.fakes import PNG, POINT, MemoryStorage

STEPS = 40


class _Access(MemoryStorage):
    """The storage as one device sees it."""

    def __init__(self, world, files):
        super().__init__(files)
        self._world = world

    def list(self):
        names = super().list()
        self._world.interfere()
        return {name for name in sorted(names) if self._world.random.random() > self._world.missing}

    def read(self, name, max_bytes):
        self._world.interfere()
        return super().read(name, max_bytes)

    def write(self, name, data):
        self._world.interfere()
        super().write(name, data)
        self._world.interfere()

    def delete(self, name):
        self._world.interfere()
        super().delete(name)


class _World:
    def __init__(self, seed, missing, folder):
        self.random = random.Random(seed)  # noqa: S311
        self.missing = missing  # share of the files that a listing does not contain
        self.files = {}
        self.running = []  # devices that synchronize at the moment
        self.is_calm = False
        self.clock = 0
        self.created, self.dropped = set(), set()
        self.devices = [db.connect(folder / f"{number}.db") for number in range(self.random.choice([2, 3]))]
        for conn in self.devices:
            assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0

    def interfere(self):
        """Something that happens during a synchronization."""
        assert not any(conn.in_transaction for conn in self.devices)
        if self.is_calm:
            return
        chance = self.random.random()
        if chance < 0.03:
            raise StorageError(Text("webdav.not_reachable"))
        if chance < 0.15:
            self.act(self.random.choice(self.devices))
        elif chance < 0.2:
            self.sync(self.random.choice(self.devices))

    def sync(self, conn):
        """A complete or interrupted synchronization of a device that has none at the moment."""
        if conn in self.running:
            return
        self.running.append(conn)
        try:
            sync(conn, _Access(self, self.files), Deletions.APPLY)
        except StorageError:
            pass
        finally:
            self.running.remove(conn)

    def _add_text(self, conn, session_id):
        text = f"text {len(self.created)}"
        self.created.add(text)
        self.clock += 1
        image = ImageData(PNG + bytes([self.random.randrange(3)]), "image/png")
        ids = [renders.add_image(conn, session_id, image)] if self.random.random() < 0.3 else []
        message_id = messages.add_message(conn, session_id, "user", text, ids)
        time = f"2026-01-01 10:{self.clock // 60:02}:{self.clock % 60:02}"
        conn.execute("UPDATE messages SET created_at = ? WHERE id = ?", (time, message_id))
        conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (time, session_id))

    def act(self, conn):
        """A change by the user."""
        ids = [row["id"] for row in conn.execute("SELECT id FROM sessions ORDER BY id")]
        action = self.random.random()
        if not ids or action < 0.25:
            session_id = sessions.create_session(conn, Kind.CONVERSATION)
            uid = f"{self.random.getrandbits(128):032x}"  # so that a seed always gives the same run
            conn.execute(
                "UPDATE sessions SET uid = ?, created_at = ? WHERE id = ?", (uid, "2026-01-01 10:00:00", session_id)
            )
            self._add_text(conn, session_id)
        elif action < 0.6:
            self._add_text(conn, self.random.choice(ids))
        elif action < 0.8:  # the content is repeated, and the time stays the same
            conn.execute(
                "UPDATE sessions SET name = CASE name WHEN 'x' THEN 'y' ELSE 'x' END, name_source = 'user' "
                "WHERE id = ?",
                (self.random.choice(ids),),
            )
        elif action < 0.97:
            session_id = self.random.choice(ids)
            self.dropped.update(message["content"] for message in messages.list_messages(conn, session_id))
            sessions.delete_session(conn, session_id)
        else:  # as after a change to another storage and back
            for uid in sorted(state_uids(conn)):
                drop_state(conn, uid)
        conn.commit()

    def settle(self):
        """Synchronize all devices without interruptions."""
        self.is_calm, self.missing = True, 0
        for _ in range(4):
            for conn in self.devices:
                self.sync(conn)

    def content(self, conn):
        return {uid: read_document(conn, find_session(conn, uid) or 0) for uid in all_uids(conn)}

    def texts(self, conn):
        return {row["content"] for row in conn.execute("SELECT content FROM messages")}


def run(seed, missing, folder):
    world = _World(seed, missing, folder)
    try:
        for _ in range(STEPS):
            conn = world.random.choice(world.devices)
            if world.random.random() < 0.5:
                world.act(conn)
            else:
                world.sync(conn)
        world.settle()
        first, *others = [world.content(conn) for conn in world.devices]
        assert all(content == first for content in others)
        assert world.created - world.texts(world.devices[0]) <= world.dropped
        assert {name.split(".")[1] for name in world.files if name.startswith("session.")} == set(first)
        before = dict(world.files)
        world.settle()
        assert world.files == before
        assert all(world.content(conn) == first for conn in world.devices)
    finally:
        for conn in world.devices:
            conn.close()


@pytest.fixture
def folder(tmp_path):
    for number in range(3):
        db.init_db(tmp_path / f"{number}.db")
        with closing(db.connect(tmp_path / f"{number}.db")) as conn:
            conn.execute("PRAGMA journal_mode = DELETE")
    return tmp_path


def test_last_state_of_a_point_counts(folder):
    files = MemoryStorage()
    with closing(db.connect(folder / "0.db")) as first, closing(db.connect(folder / "1.db")) as second:
        set_state(first, "a" * 32, POINT, "known")
        set_state(second, "a" * 32, POINT, "wrong")
        for conn, time in ((first, "2026-01-01 10:00:00"), (second, "2026-01-01 11:00:00")):
            conn.execute("UPDATE sessions SET updated_at = ?", (time,))
            conn.commit()
        for conn in (first, second, first):
            sync(conn, files, Deletions.APPLY)
        for conn in (first, second):
            assert all_uids(conn) == {"a" * 32}
            assert point_states(conn, ["a" * 32]) == {"a" * 32: "wrong"}
        set_state(first, "a" * 32, POINT, "open")
        first.execute("UPDATE sessions SET updated_at = '2026-01-01 12:00:00'")
        first.commit()
        for conn in (first, second):
            sync(conn, files, Deletions.APPLY)
            assert point_states(conn, ["a" * 32]) == {"a" * 32: "open"}


@pytest.mark.parametrize("missing", [0, 0.1])
@pytest.mark.parametrize("seed", range(20))
def test_all_devices_end_with_the_same_sessions(folder, seed, missing):
    run(seed, missing, folder)
