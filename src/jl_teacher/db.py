"""SQLite connection handling and migrations."""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

# SQL files numbered without gaps. PRAGMA user_version of a database is the number of the last file applied to it.
MIGRATIONS_DIR = Path(__file__).with_name("migrations")


class MigrationError(Exception):
    """The database does not fit the app and cannot be migrated. Its content is unchanged."""


def connect(db_path: Path) -> sqlite3.Connection:
    """Open a connection with row access by name and enforced foreign keys.

    Args:
        db_path: Path of the SQLite file; parent directories are created if needed.

    Returns:
        The connection. The caller closes it.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Keep all other connections from writing until the end of the block. An exception undoes all changes.

    Args:
        conn: The database connection.

    Yields:
        Nothing. The changes are committed after the block.

    Raises:
        BaseException: Whatever the block raises.
        sqlite3.OperationalError: If another connection keeps the database locked.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


@contextmanager
def exclusive(path: Path) -> Iterator[bool]:
    """Reserve something for the block, across all processes.

    Args:
        path: File that stands for it. The system releases it if the process ends.

    Yields:
        Whether it is reserved. False if another process has reserved it.
    """
    with closing(sqlite3.connect(path, timeout=0)) as conn:
        try:
            conn.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            is_free = False
        else:
            is_free = True
        yield is_free


def backup_path(db_path: Path) -> Path:
    """The copy of the database from before the last migration.

    Args:
        db_path: The database.

    Returns:
        The path of the copy, which may not exist.
    """
    return db_path.with_name(f"{db_path.name}.bak")


def latest_version() -> int:
    """The version of the database structure that this app uses.

    Returns:
        The number of the newest migration.
    """
    return len(list(MIGRATIONS_DIR.glob("*.sql")))


def init_db(db_path: Path) -> None:
    """Create the database or apply the missing migrations, all of them or none.

    Args:
        db_path: The database.

    Raises:
        MigrationError: If a migration or the backup fails, or if the database belongs to a newer version of the app.
    """
    with closing(connect(db_path)) as conn:
        conn.autocommit = True  # otherwise executescript() commits the open transaction
        conn.execute("PRAGMA foreign_keys = OFF")  # otherwise DROP TABLE deletes the rows that refer to the table
        try:
            conn.execute("BEGIN IMMEDIATE")
            _migrate(conn, db_path)
            conn.execute("COMMIT")
        except (sqlite3.Error, OSError) as exc:
            raise MigrationError(f"The database {db_path} could not be updated and is unchanged: {exc}") from exc
        finally:
            if conn.in_transaction:
                conn.execute("ROLLBACK")


def _migrate(conn: sqlite3.Connection, db_path: Path) -> None:
    """Apply the missing migrations within the open transaction, after a backup of an existing database."""
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(files):
        raise MigrationError(f"The app is older than the database {db_path}. Please update the app.")
    if version == len(files):
        return
    if conn.execute("SELECT COUNT(*) FROM sqlite_schema").fetchone()[0]:
        back_up(db_path, backup_path(db_path))
    for file in files[version:]:
        logger.info("Applying migration %s", file.name)
        conn.executescript(file.read_text(encoding="utf-8"))
    if orphans := {row["table"] for row in conn.execute("PRAGMA foreign_key_check")}:
        raise sqlite3.IntegrityError(f"rows with missing references in {', '.join(sorted(orphans))}")
    conn.execute(f"PRAGMA user_version = {len(files)}")


def back_up(db_path: Path, path: Path) -> None:
    """Copy the committed content of the database, including the WAL file. An existing file is replaced.

    Args:
        db_path: The database.
        path: The file for the copy.
    """
    path.unlink(missing_ok=True)
    # a separate connection, because SQLite cannot copy from one with a write transaction
    with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(path)) as target:
        source.backup(target)
    logger.info("Database copied to %s", path)
