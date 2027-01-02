"""Synchronization of the sessions with a storage that other devices use as well.

Every version of a session knows the ids of the versions before it. A version that is not among them was made on another
device at the same time. The newer one keeps the session, the other one becomes a session of its own.
"""

import logging
import sqlite3
from collections.abc import Callable, Collection
from enum import Enum, auto

from jl_teacher.db import transaction
from jl_teacher.repository.document_format import DocumentError, NewerFormatError
from jl_teacher.repository.documents import all_uids
from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.sync_state import drop_state, old_orphans, set_synced, state_uids, use_storage
from jl_teacher.services.sync_files import Incomplete, SyncFiles
from jl_teacher.services.sync_session import SessionSync, SyncResult
from jl_teacher.storage.base import CloudStorage

logger = logging.getLogger(__name__)

# More deletions than both limits need the consent of the user
MAX_DELETIONS = 5
MAX_DELETED_SHARE = 0.2


class Deletions(Enum):
    """What happens to an unusual number of deletions."""

    ASK = auto()  # nothing is deleted, SyncResult.held is their number
    APPLY = auto()
    UNDO = auto()  # the sessions are restored on all devices


def sync(
    conn: sqlite3.Connection,
    storage: CloudStorage,
    deletions: Deletions = Deletions.ASK,
    is_busy: Callable[[int], bool] = lambda _: False,
) -> SyncResult:
    """Exchange all sessions with the storage. It can be interrupted at any time without a loss.

    Only one synchronization of a database may run at a time.

    Args:
        conn: A connection without an open transaction. It is not blocked while files are transferred.
        storage: The storage.
        deletions: What to do if many sessions would be deleted.
        is_busy: True for the local id of a session that must not change at the moment.

    Returns:
        What was changed, and what the user has to know.

    Raises:
        StorageError: If the storage cannot be used.
    """
    with transaction(conn):
        use_storage(conn, storage.id)
    files = SyncFiles(storage)
    result = SyncResult()
    session_sync = SessionSync(conn, files, is_busy, result)
    uids = all_uids(conn) | state_uids(conn)
    planned = {uid for uid in sorted(uids) if session_sync.is_deletion(uid)}  # a fixed order can be repeated
    if deletions is Deletions.UNDO:
        with transaction(conn):
            for uid in planned:
                drop_state(conn, uid)
    elif deletions is Deletions.ASK and len(planned) > max(MAX_DELETIONS, MAX_DELETED_SHARE * _visible(conn, uids)):
        result.held = len(planned)
    else:
        session_sync.deletable = planned
    held = planned if result.held else set()
    _run_all(session_sync, sorted((uids | set(files.versions)) - held), result)
    _delete_old_images(conn, files)
    with transaction(conn):
        set_synced(conn)
    return result


def _visible(conn: sqlite3.Connection, uids: Collection[str]) -> int:
    """The number of sessions that the user knows of, without assessed points."""
    points = conn.execute("SELECT count(*) FROM sessions WHERE kind = ?", (Kind.POINT,)).fetchone()
    return len(uids) - int(points[0])


def _run_all(session_sync: SessionSync, uids: list[str], result: SyncResult) -> None:
    session_sync.queue.extend(uids)
    while session_sync.queue:
        uid = session_sync.queue.popleft()
        try:
            session_sync.run(uid)
        except Incomplete:
            result.waiting += 1
        except NewerFormatError:
            result.newer += 1
        except DocumentError as exc:
            logger.warning("Session %s is not synchronized: %s", uid, exc)
            result.damaged += 1


def _delete_old_images(conn: sqlite3.Connection, files: SyncFiles) -> None:
    """Delete the images of deleted sessions, but not at once, because another device can still need them."""
    used = all_uids(conn) | {uid for uid, versions in files.versions.items() if versions}
    with transaction(conn):
        orphans = old_orphans(conn, {uid for uid, images in files.images.items() if images} - used)
    for uid in sorted(orphans):
        files.delete_images(uid)
