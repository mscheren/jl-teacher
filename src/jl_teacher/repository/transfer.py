"""Export of all sessions as a database file, and import of the sessions of such a file."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TypedDict

from jl_teacher.db import MigrationError, connect, init_db, latest_version
from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.validation import add_functions

logger = logging.getLogger(__name__)

NOT_AN_EXPORT = "The file is damaged or not an export of JL Teacher. Nothing was imported."
NEWER_VERSION = "The file was created by a newer version of the app. Please update the app first."

# Every row that the app could not show or that would be unsafe, for example an image that is served as HTML
INVALID_ROWS = f"""
    SELECT 1 FROM sessions WHERE kind NOT IN ({", ".join("?" * len(Kind))}) OR NOT is_uid(uid)
    OR NOT is_text(name) OR name = '' OR NOT is_time(created_at) OR NOT is_time(updated_at)
    UNION ALL SELECT 1 FROM images WHERE image_type(substr(data, 1, 16)) IS NOT mime
    UNION ALL SELECT 1 FROM renders WHERE NOT is_render(result) OR NOT is_time(created_at)
    OR render_status(result) IS NOT json_extract(result, '$.status')
    UNION ALL SELECT 1 FROM corrections WHERE NOT is_text(text) OR NOT is_correction(result) OR NOT is_time(created_at)
    UNION ALL SELECT 1 FROM lookups WHERE NOT is_text(query) OR NOT is_lookup(result) OR NOT is_time(created_at)
    UNION ALL SELECT 1 FROM conversations
    WHERE NOT is_text(scenario) OR NOT is_text(learner_role) OR NOT is_text(partner_role)
    UNION ALL SELECT 1 FROM impressions WHERE NOT is_text(text) OR NOT is_text(note) OR NOT is_time(created_at)
    OR (text = '' AND source <> 'photo') OR typeof(revision) <> 'integer' OR revision >= 2147483648
    UNION ALL SELECT 1 FROM sessions AS s LEFT JOIN impressions AS i ON i.session_id = s.id
    LEFT JOIN renders AS r ON r.session_id = s.id WHERE (s.kind = 'impression') <> (i.session_id IS NOT NULL)
    OR coalesce(i.source = 'photo', 0) <> coalesce(json_extract(r.result, '$.status') IN ('unread', 'read'), 0)
    OR (i.source <> 'photo' AND r.session_id IS NOT NULL)
    UNION ALL SELECT 1 FROM messages WHERE NOT is_text(content) OR NOT is_time(created_at)
    LIMIT 1
"""  # noqa: S608  # nosec B608  # contains only placeholders

# session_map: id in the file -> new id. A session that exists already has the same uid.
COPY = (
    """
    INSERT INTO temp.session_map
    SELECT id, (SELECT coalesce(max(id), 0) FROM main.session_ids) + row_number() OVER (ORDER BY id)
    FROM source.sessions AS new WHERE uid NOT IN (SELECT uid FROM main.sessions)
    """,
    "INSERT INTO main.session_ids SELECT new FROM temp.session_map",
    """
    INSERT INTO main.sessions (id, kind, name, name_source, created_at, updated_at, uid)
    SELECT m.new, s.kind, s.name, s.name_source, s.created_at, s.updated_at, s.uid
    FROM source.sessions AS s JOIN temp.session_map AS m ON m.old = s.id
    """,
    """
    INSERT INTO main.images (id, session_id, sha256, mime, data, created_at)
    SELECT i.id + :image, m.new, i.sha256, i.mime, i.data, i.created_at
    FROM source.images AS i JOIN temp.session_map AS m ON m.old = i.session_id
    """,
    """
    INSERT INTO main.renders (session_id, image_id, result, created_at)
    SELECT m.new, r.image_id + :image, r.result, r.created_at
    FROM source.renders AS r JOIN temp.session_map AS m ON m.old = r.session_id
    """,
    """
    INSERT INTO main.messages (id, session_id, role, content, created_at)
    SELECT t.id + :message, m.new, t.role, t.content, t.created_at
    FROM source.messages AS t JOIN temp.session_map AS m ON m.old = t.session_id
    """,
    """
    INSERT INTO main.message_images (message_id, image_id, position)
    SELECT a.message_id + :message, a.image_id + :image, a.position
    FROM source.message_images AS a JOIN source.messages AS t ON t.id = a.message_id
    JOIN temp.session_map AS m ON m.old = t.session_id
    """,
    """
    INSERT INTO main.corrections (session_id, text, result, created_at)
    SELECT m.new, c.text, c.result, c.created_at
    FROM source.corrections AS c JOIN temp.session_map AS m ON m.old = c.session_id
    """,
    """
    INSERT INTO main.lookups (session_id, query, result, created_at)
    SELECT m.new, l.query, l.result, l.created_at
    FROM source.lookups AS l JOIN temp.session_map AS m ON m.old = l.session_id
    """,
    """
    INSERT INTO main.impressions (session_id, source, text, note, revision, created_at)
    SELECT m.new, i.source, i.text, i.note, i.revision, i.created_at
    FROM source.impressions AS i JOIN temp.session_map AS m ON m.old = i.session_id
    """,
    """
    INSERT INTO main.conversations (session_id, scenario, learner_role, partner_role)
    SELECT m.new, c.scenario, c.learner_role, c.partner_role
    FROM source.conversations AS c JOIN temp.session_map AS m ON m.old = c.session_id
    """,
)


class TransferError(ValueError):
    """The file cannot be imported. The message is safe to show to users."""


class ImportResult(TypedDict):
    """Number of sessions that were added, and of those that existed already."""

    added: int
    skipped: int


def export_sessions(db_path: Path, target: Path) -> None:
    """Write all sessions to the new file `target`, without the remains of deleted ones and the state of the sync."""
    with closing(connect(db_path)) as conn:
        conn.execute("VACUUM INTO ?", (str(target),))
    with closing(sqlite3.connect(target)) as conn:
        conn.executescript(
            "PRAGMA secure_delete = ON; DELETE FROM sync_state; DELETE FROM sync_meta; DELETE FROM sync_orphans;"
        )


def import_sessions(db_path: Path, file: Path) -> ImportResult:
    """Add the sessions of an export that do not exist yet, all of them or none.

    Args:
        db_path: The database of the app.
        file: The export. It is updated to the current structure of the database.

    Raises:
        TransferError: If the file is not a valid export or belongs to a newer version of the app.
    """
    with closing(connect(db_path)) as conn:
        _prepare(file, _columns(conn))
        conn.autocommit = True  # ATTACH does not work within a transaction
        conn.execute("PRAGMA trusted_schema = OFF")
        conn.execute("ATTACH ? AS source", (str(file),))
        conn.execute("CREATE TEMP TABLE session_map (old INTEGER PRIMARY KEY, new INTEGER NOT NULL)")
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = _copy(conn)
            conn.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            logger.warning("Import rejected: %s", exc)
            raise TransferError(NOT_AN_EXPORT) from exc
        finally:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
    logger.info("Sessions imported: %d added, %d skipped", result["added"], result["skipped"])
    return result


def _copy(conn: sqlite3.Connection) -> ImportResult:
    offsets = conn.execute(
        "SELECT (SELECT coalesce(max(id), 0) FROM main.images) AS image, "
        "(SELECT coalesce(max(id), 0) FROM main.messages) AS message"
    ).fetchone()
    for statement in COPY:
        conn.execute(statement, dict(offsets))
    added = conn.execute("SELECT COUNT(*) FROM temp.session_map").fetchone()[0]
    return {"added": added, "skipped": conn.execute("SELECT COUNT(*) FROM source.sessions").fetchone()[0] - added}


def _columns(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    """Table and name of every column."""
    rows = conn.execute(
        "SELECT t.name, c.name FROM sqlite_schema AS t JOIN pragma_table_info(t.name) AS c WHERE t.type = 'table'"
    )
    return {(row[0], row[1]) for row in rows}


def _prepare(file: Path, columns: set[tuple[str, str]]) -> None:
    """Check an untrusted file and apply the missing migrations to it.

    Args:
        columns: The columns that the file must have after the migrations.
    """
    try:
        with closing(connect(file)) as conn:
            conn.execute("PRAGMA trusted_schema = OFF")
            types = {row["name"]: row["type"] for row in conn.execute("SELECT name, type FROM sqlite_schema")}
            if types.get("sessions") != "table" or not {"table", "index"}.issuperset(types.values()):
                raise TransferError(NOT_AN_EXPORT)
            if conn.execute("PRAGMA user_version").fetchone()[0] > latest_version():
                raise TransferError(NEWER_VERSION)
        init_db(file)
        with closing(connect(file)) as conn:
            conn.execute("PRAGMA trusted_schema = OFF")
            add_functions(conn)
            is_valid = (
                conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                and conn.execute("PRAGMA foreign_key_check").fetchone() is None
                and columns <= _columns(conn)
                and conn.execute(INVALID_ROWS, tuple(Kind)).fetchone() is None
            )
    except (sqlite3.Error, MigrationError) as exc:
        logger.warning("Import rejected: %s", exc)
        raise TransferError(NOT_AN_EXPORT) from exc
    if not is_valid:
        raise TransferError(NOT_AN_EXPORT)
