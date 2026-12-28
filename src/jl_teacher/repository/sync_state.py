"""What this device knows about the last synchronization."""

import json
import sqlite3
from dataclasses import dataclass

ORPHAN_PERIOD = "-1 day"  # longer than any synchronization of another device that is uploading images at the moment


@dataclass(frozen=True)
class SyncState:
    """The version of a session that this device synchronized last."""

    version: str
    content_hash: str
    history: frozenset[str]  # ids of all versions before it


def use_storage(conn: sqlite3.Connection, storage: str) -> None:
    """Forget the state of another storage, so that nothing there is mistaken for a deletion. The caller commits.

    Args:
        conn: The database connection.
        storage: Identifies the storage.
    """
    row = conn.execute("SELECT storage FROM sync_meta").fetchone()
    if row is None or row["storage"] != storage:
        conn.execute("DELETE FROM sync_state")
        conn.execute("DELETE FROM sync_orphans")
        conn.execute("INSERT OR REPLACE INTO sync_meta (id, storage) VALUES (1, ?)", (storage,))


def set_synced(conn: sqlite3.Connection) -> None:
    """Store the end of a synchronization. The caller commits.

    Args:
        conn: The database connection.
    """
    conn.execute("UPDATE sync_meta SET synced_at = CURRENT_TIMESTAMP")


def synced_at(conn: sqlite3.Connection, storage: str) -> str | None:
    """The end of the last synchronization.

    Args:
        conn: The database connection.
        storage: Identifies the storage.

    Returns:
        The time in UTC, None if there was none with this storage.
    """
    row = conn.execute("SELECT synced_at FROM sync_meta WHERE storage = ?", (storage,)).fetchone()
    return row["synced_at"] if row else None


def state_uids(conn: sqlite3.Connection) -> set[str]:
    """The sessions that were synchronized before.

    Args:
        conn: The database connection.

    Returns:
        The uids of the sessions.
    """
    return {row["uid"] for row in conn.execute("SELECT uid FROM sync_state")}


def get_state(conn: sqlite3.Connection, uid: str) -> SyncState | None:
    """What is known about a session in the storage.

    Args:
        conn: The database connection.
        uid: The uid of the session.

    Returns:
        The state, None if the session was never synchronized.
    """
    row = conn.execute("SELECT version, content_hash, history FROM sync_state WHERE uid = ?", (uid,)).fetchone()
    return SyncState(row["version"], row["content_hash"], frozenset(json.loads(row["history"]))) if row else None


def set_state(conn: sqlite3.Connection, uid: str, state: SyncState) -> None:
    """Create or replace the state of a session. The caller commits.

    Args:
        conn: The database connection.
        uid: The uid of the session.
        state: The version that both sides have.
    """
    conn.execute(
        "INSERT OR REPLACE INTO sync_state (uid, version, content_hash, history) VALUES (?, ?, ?, ?)",
        (uid, state.version, state.content_hash, json.dumps(sorted(state.history))),
    )


def drop_state(conn: sqlite3.Connection, uid: str) -> None:
    """Treat the session as never synchronized. The caller commits.

    Args:
        conn: The database connection.
        uid: The uid of the session.
    """
    conn.execute("DELETE FROM sync_state WHERE uid = ?", (uid,))


def old_orphans(conn: sqlite3.Connection, uids: set[str]) -> set[str]:
    """Remember which sessions have images without a version in the storage. The caller commits.

    Args:
        conn: The database connection.
        uids: All sessions that are in this state now.

    Returns:
        Those that have been in this state for ORPHAN_PERIOD.
    """
    conn.execute("DELETE FROM sync_orphans WHERE uid NOT IN (SELECT value FROM json_each(?))", (json.dumps([*uids]),))
    conn.executemany("INSERT OR IGNORE INTO sync_orphans (uid) VALUES (?)", [(uid,) for uid in uids])
    rows = conn.execute("SELECT uid FROM sync_orphans WHERE found_at <= datetime('now', ?)", (ORPHAN_PERIOD,))
    return {row["uid"] for row in rows}
