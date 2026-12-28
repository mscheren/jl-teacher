"""Runs the synchronization in the background, one at a time, and knows its state."""

import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from typing import TypedDict

from jl_teacher.catalogue import Text, UserText
from jl_teacher.db import back_up, connect, exclusive
from jl_teacher.repository.documents import all_uids
from jl_teacher.repository.sync_state import synced_at
from jl_teacher.runtime import RuntimeHolder
from jl_teacher.services.sync import Deletions, sync
from jl_teacher.services.sync_files import SyncFiles
from jl_teacher.services.sync_session import SyncResult
from jl_teacher.storage.base import CloudStorage, LoginError, StorageError
from jl_teacher.storage.connection import Connection

logger = logging.getLogger(__name__)

CHANGE_DELAY = 30.0  # seconds after the last change
RETRY_DELAY = 300.0  # after an error, for example without a network
WAIT_SECONDS = 60.0  # afterwards the learning focus is created without the latest sessions of other devices
UNEXPECTED = Text("storage.unexpected")


class SyncStatus(TypedDict):
    """The state of the synchronization."""

    is_running: bool
    synced_at: str | None  # in UTC
    error: UserText | None
    needs_login: bool
    held: int  # see SyncResult
    waiting: int
    damaged: int
    newer: int
    revision: int  # increases with every change of the sessions by a synchronization


class Preview(TypedDict):
    """Number of sessions before the first synchronization."""

    here: int
    storage: int
    both: int


class _Changes:
    """Which sessions were changed by the synchronization and when. The revision increases with every change."""

    def __init__(self) -> None:
        self.revision = int(time.time())  # so that it also increases with a restart
        self._revisions: dict[int, int] = {}  # by local id of the session

    def add(self, session_ids: set[int]) -> None:
        """Note the sessions of one synchronization.

        Args:
            session_ids: The local ids.
        """
        if session_ids:
            self.revision += 1
            self._revisions.update(dict.fromkeys(session_ids, self.revision))

    def since(self, revision: int) -> list[int]:
        """The sessions that were changed after a revision.

        Args:
            revision: The last known revision.

        Returns:
            The local ids in ascending order.
        """
        return sorted(session_id for session_id, last in self._revisions.items() if last > revision)


class Synchronizer:
    """Owns the storage that is connected in the settings."""

    def __init__(
        self,
        runtime: RuntimeHolder,
        open_storage: Callable[[Connection], CloudStorage],
        is_busy: Callable[[int], bool],
    ):
        self._runtime = runtime
        self._open_storage = open_storage
        self._is_busy = is_busy
        self._storage: tuple[Connection, CloudStorage] | None = None
        self._run_lock = threading.Lock()  # held while files are read or written
        self._condition = threading.Condition()  # protects everything below
        self._thread: threading.Thread | None = None
        self._due: float | None = None
        self._deletions = Deletions.ASK
        self._started = self._finished = 0
        self._result = SyncResult()
        self._error: StorageError | None = None
        self._changes = _Changes()

    @property
    def is_connected(self) -> bool:
        """True if the settings contain a storage."""
        return self._connection() is not None

    def _connection(self) -> Connection | None:
        return self._runtime.current().settings.storage

    def _current_storage(self, connection: Connection) -> CloudStorage:
        if self._storage is None or self._storage[0] != connection:
            self._storage = connection, self._open_storage(connection)
        return self._storage[1]

    def request(self, delay: float = 0, deletions: Deletions = Deletions.ASK) -> None:
        """Synchronize in the background. A later request replaces one that still waits.

        Args:
            delay: The wait in seconds.
            deletions: What to do if many sessions would be deleted.
        """
        if self._connection() is None:
            return
        with self._condition:
            now = time.monotonic()
            if self._due is None or self._due > now or not delay:
                self._due = now + delay
            if deletions is not Deletions.ASK:
                self._deletions = deletions
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="sync", daemon=True)
                self._thread.start()
            self._condition.notify_all()

    def run_and_wait(self, timeout: float = WAIT_SECONDS) -> bool:
        """Synchronize now.

        Args:
            timeout: The longest wait in seconds.

        Returns:
            False if it is not finished in time, if it failed or if there is no storage.
        """
        if self._connection() is None:
            return False
        with self._condition:
            target = self._started + 1
        self.request()
        with self._condition:
            is_finished = self._condition.wait_for(lambda: self._finished >= target, timeout)
            return is_finished and self._error is None

    def _work(self) -> None:
        """Run until nothing is due anymore."""
        while True:
            with self._condition:
                while self._due is not None and (delay := self._due - time.monotonic()) > 0:
                    self._condition.wait(delay)
                if self._due is None:
                    self._thread = None
                    return
                self._due = None
                deletions, self._deletions = self._deletions, Deletions.ASK
                self._started += 1
            try:
                self._run(deletions)
            finally:
                with self._condition:
                    self._finished += 1
                    self._condition.notify_all()

    def _run(self, deletions: Deletions) -> None:
        error: StorageError | None = None
        result = None
        with self._run_lock:
            connection = self._connection()
            if connection is None:
                return
            try:
                result = self._sync(connection, deletions)
            except StorageError as exc:
                logger.warning("Synchronization stopped: %s", exc)
                error = exc
            except Exception as exc:  # pylint: disable=broad-exception-caught  # the next one may work
                logger.exception("Synchronization failed: %s", exc)
                error = StorageError(UNEXPECTED)
        with self._condition:
            self._error = error
            if result:
                self._result = result
                self._changes.add(result.changed)
        if error and not isinstance(error, LoginError):
            self.request(RETRY_DELAY)

    def _sync(self, connection: Connection, deletions: Deletions) -> SyncResult | None:
        db_path = self._runtime.current().settings.db_path
        with exclusive(db_path.with_name(f"{db_path.name}.sync-lock")) as is_free:
            if not is_free:
                logger.info("Another process synchronizes the sessions")
                return None
            with closing(connect(db_path)) as conn:
                result = sync(conn, self._current_storage(connection), deletions, self._is_busy)
        logger.info("Synchronization finished: %s", result)
        return result

    @staticmethod
    def preview(conn: sqlite3.Connection, storage: CloudStorage) -> Preview:
        """Check the access to a storage that is not connected yet, and count the sessions.

        Args:
            conn: The database connection.
            storage: The storage.

        Returns:
            The number of sessions here, in the storage and in both.

        Raises:
            StorageError: If the storage cannot be used.
        """
        storage.check()
        here = all_uids(conn)
        there = {uid for uid, versions in SyncFiles(storage).versions.items() if versions}
        return {"here": len(here), "storage": len(there), "both": len(here & there)}

    def start(self) -> None:
        """Begin with the storage that was connected now. The database is copied before."""
        db_path = self._runtime.current().settings.db_path
        back_up(db_path, db_path.with_name(f"{db_path.name}.before-sync.bak"))
        self.forget()
        self.request()

    def forget(self) -> None:
        """Drop the results of the previous connection."""
        with self._condition:
            self._due = None
            self._result, self._error = SyncResult(), None
            self._condition.notify_all()

    def delete_files(self, disconnect: Callable[[], None]) -> None:
        """Delete all files of the app in the connected storage.

        Args:
            disconnect: Called at the end, before a synchronization can upload the sessions again.

        Raises:
            StorageError: If the storage cannot be used.
        """
        with self._run_lock:
            connection = self._connection()
            if connection is None:
                return
            SyncFiles(self._current_storage(connection)).delete_all()
            disconnect()

    def status(self) -> SyncStatus:
        """The present state.

        Returns:
            The state for the page.
        """
        settings = self._runtime.current().settings
        last = None
        if settings.storage:
            with closing(connect(settings.db_path)) as conn:
                last = synced_at(conn, self._current_storage(settings.storage).id)
        with self._condition:
            return {
                "is_running": self._started > self._finished,
                "synced_at": last,
                "error": self._error.text if self._error else None,
                "needs_login": isinstance(self._error, LoginError),
                "held": self._result.held,
                "waiting": self._result.waiting,
                "damaged": self._result.damaged,
                "newer": self._result.newer,
                "revision": self._changes.revision,
            }

    def changed_since(self, revision: int) -> list[int]:
        """The sessions that a synchronization changed.

        Args:
            revision: The last known revision.

        Returns:
            The local ids in ascending order.
        """
        with self._condition:
            return self._changes.since(revision)
