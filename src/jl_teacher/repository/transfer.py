"""Export of all sessions as a database file, and import of the sessions of such a file."""

import logging
import sqlite3
from collections.abc import Container, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import TypedDict

from jl_teacher.db import MigrationError, connect, init_db, latest_version, transaction
from jl_teacher.images import ImageData, validate_image
from jl_teacher.repository.document_format import MAX_IMAGE_BYTES, DocumentError, SessionDocument
from jl_teacher.repository.documents import all_uids, read_document, read_image, write_document

logger = logging.getLogger(__name__)

NOT_AN_EXPORT = "The file is damaged or not an export of JL Teacher. Nothing was imported."
NEWER_VERSION = "The file was created by a newer version of the app. Please update the app first."

# Checked in SQL, because bytes() of a number allocates as much memory
INVALID_IMAGES = "SELECT 1 FROM images WHERE typeof(data) <> 'blob' OR length(data) > ? LIMIT 1"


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

    Returns:
        How many sessions were added and skipped.

    Raises:
        TransferError: If the file is not a valid export or belongs to a newer version of the app.
    """
    with closing(connect(db_path)) as conn:
        _prepare(file, _columns(conn))
        with closing(connect(file)) as source, transaction(conn):
            source.execute("PRAGMA trusted_schema = OFF")
            result = _copy(source, conn)
    logger.info("Sessions imported: %d added, %d skipped", result["added"], result["skipped"])
    return result


@contextmanager
def _untrusted() -> Iterator[None]:
    """Report every error of the block as a TransferError. The log contains no content of the file."""
    try:
        yield
    except TransferError:
        raise
    except (sqlite3.Error, MigrationError, ValueError, TypeError, RecursionError) as exc:
        logger.warning("Import rejected: %s", exc if isinstance(exc, DocumentError) else type(exc).__name__)
        raise TransferError(NOT_AN_EXPORT) from exc


def _copy(source: sqlite3.Connection, target: sqlite3.Connection) -> ImportResult:
    """Copy one session after the other, because all images together can be larger than the memory."""
    result: ImportResult = {"added": 0, "skipped": 0}
    existing, seen = all_uids(target), set[str]()
    with _untrusted():
        session_ids = [row["id"] for row in source.execute("SELECT id FROM sessions ORDER BY id")]
    for session_id in session_ids:
        with _untrusted():
            document, images = _read(source, session_id, existing)
            if document.uid in seen:
                raise DocumentError("A session exists twice.")
        seen.add(document.uid)
        if document.uid in existing:
            result["skipped"] += 1
            continue
        write_document(target, document, images)
        result["added"] += 1
    return result


def _read(
    source: sqlite3.Connection, session_id: int, existing: Container[str]
) -> tuple[SessionDocument, dict[str, ImageData]]:
    """A checked session, with its images if it does not exist yet. Raises a ValueError if something is not valid."""
    document = read_document(source, session_id)
    if document is None:
        raise DocumentError("A session is missing.")
    # Rejects what other devices could not read, for example JSON that is nested too deeply
    SessionDocument.model_validate_json(document.model_dump_json())
    images: dict[str, ImageData] = {}
    for sha256 in document.images() if document.uid not in existing else ():
        image = validate_image(read_image(source, document.uid, sha256) or b"", MAX_IMAGE_BYTES)
        if image.sha256 != sha256:
            raise DocumentError("An image is damaged.")
        images[sha256] = image
    return document, images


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
    with _untrusted():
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
            is_valid = (
                conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                and conn.execute("PRAGMA foreign_key_check").fetchone() is None
                and columns <= _columns(conn)
                and conn.execute(INVALID_IMAGES, (MAX_IMAGE_BYTES,)).fetchone() is None
            )
    if not is_valid:
        raise TransferError(NOT_AN_EXPORT)
