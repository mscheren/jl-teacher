"""Creation and migration of the database. `existing_db` is a database of version 1.0.0, which has no version number."""

import json
import re
import shutil
import sqlite3
from contextlib import closing

import pytest

from jl_teacher import db
from jl_teacher.repository import sessions
from jl_teacher.repository.sessions import Kind

TABLES = (
    "sessions",
    "session_ids",
    "images",
    "renders",
    "messages",
    "message_images",
    "corrections",
    "conversations",
)
NEW_COLUMNS = ("uid", "help", "is_misheard")
LATEST = len(list(db.MIGRATIONS_DIR.glob("*.sql")))


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "app.db"


@pytest.fixture
def existing_db(db_path):
    with closing(db.connect(db_path)) as conn:
        conn.executescript((db.MIGRATIONS_DIR / "0001_initial.sql").read_text(encoding="utf-8"))
        conn.executescript("""
            INSERT INTO session_ids VALUES (3), (4), (5), (9);
            INSERT INTO sessions VALUES
                (3, 'kanji', '往人', 'inferred', '2026-01-01 10:00:00', '2026-01-02 10:00:00'),
                (4, 'correction', 'Mine', 'user', '2026-01-03 10:00:00', '2026-01-03 10:00:00'),
                (5, 'conversation', 'Café', 'inferred', '2026-01-04 10:00:00', '2026-01-04 10:00:00');
            INSERT INTO images (id, session_id, sha256, mime, data) VALUES (7, 3, 'abc', 'image/png', x'00FF');
            INSERT INTO renders (session_id, image_id, result) VALUES (3, 7, '{}');
            INSERT INTO messages (id, session_id, role, content) VALUES (1, 3, 'user', 'Q'), (2, 5, 'assistant', 'A');
            INSERT INTO message_images VALUES (1, 7, 0);
            INSERT INTO corrections (session_id, text, result) VALUES (4, '学校行く', '{}');
            INSERT INTO conversations VALUES (5, 'Café', 'Guest', 'Waiter');
        """)
    return db_path


@pytest.fixture
def migrations(tmp_path, monkeypatch):
    """A copy of the migrations, to which a test can add its own."""
    copy = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, copy)
    monkeypatch.setattr(db, "MIGRATIONS_DIR", copy)
    return copy


def _content(path):
    """All rows of the tables of version 1.0.0 without the columns that it did not have."""
    with closing(db.connect(path)) as conn:
        rows = {table: conn.execute(f"SELECT * FROM {table}").fetchall() for table in TABLES}  # noqa: S608
    return {
        table: [{key: row[key] for key in row.keys() if key not in NEW_COLUMNS} for row in rows[table]]
        for table in rows
    }


def _schema(path):
    with closing(db.connect(path)) as conn:
        return [tuple(row) for row in conn.execute("SELECT type, name, sql FROM sqlite_schema ORDER BY name")]


def _version(path):
    with closing(db.connect(path)) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def test_migrations_are_numbered_without_gaps():
    numbers = [int(path.name.split("_")[0]) for path in sorted(db.MIGRATIONS_DIR.glob("*.sql"))]
    assert numbers == list(range(1, LATEST + 1))


def test_new_database_has_the_latest_version_and_no_backup(db_path):
    db.init_db(db_path)
    assert _version(db_path) == LATEST
    assert [path.name for path in db_path.parent.iterdir()] == ["app.db"]


def test_existing_database_keeps_its_content(existing_db, tmp_path):
    before = _content(existing_db)
    assert all(before.values())
    db.init_db(existing_db)
    assert _content(existing_db) == before
    assert _version(existing_db) == LATEST
    db.init_db(tmp_path / "new.db")
    assert _schema(existing_db) == _schema(tmp_path / "new.db")


def test_existing_sessions_get_uids_made_of_function_and_time(existing_db):
    with closing(db.connect(existing_db)) as conn:
        conn.execute(
            "INSERT INTO sessions (id, kind, name, created_at) VALUES "
            "(6, 'kanji', 'Same time', '2026-01-01 10:00:00'), (7, 'correction', 'Same time', '2026-01-01 10:00:00')"
        )
        conn.commit()
    db.init_db(existing_db)
    with closing(db.connect(existing_db)) as conn:
        uids = {row["id"]: row["uid"] for row in conn.execute("SELECT id, uid FROM sessions")}
        new = sessions.get_session(conn, sessions.create_session(conn, Kind.KANJI))
    assert uids == {
        3: "kanji-20260101-100000-1",
        4: "correction-20260103-100000-1",
        5: "conversation-20260104-100000-1",
        6: "kanji-20260101-100000-2",
        7: "correction-20260101-100000-1",
    }
    assert re.fullmatch("[0-9a-f]{32}", new["uid"])


def test_references_to_migrated_sessions_still_work(existing_db):
    db.init_db(existing_db)
    with closing(db.connect(existing_db)) as conn:
        for session_id in (3, 4, 5):
            assert sessions.delete_session(conn, session_id)
        for table in set(TABLES) - {"session_ids"}:
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO messages (session_id, role, content) VALUES (3, 'user', 'Late')")
        assert sessions.create_session(conn, Kind.KANJI) == 10


def _migrated(db_path, migrations, version, script):
    """Create a database of an older version, add rows and migrate it."""
    newer = [path for path in migrations.glob("*.sql") if int(path.name[:4]) > version]
    contents = {path: path.read_text(encoding="utf-8") for path in newer}
    for path in newer:
        path.unlink()
    db.init_db(db_path)
    with closing(db.connect(db_path)) as conn:
        conn.executescript(script)
    for path, content in contents.items():
        path.write_text(content, encoding="utf-8")
    db.init_db(db_path)


def test_message_without_mistakes_is_removed_from_summaries(db_path, migrations):
    _migrated(
        db_path,
        migrations,
        10,
        """
        INSERT INTO sessions (id, kind, name, uid) VALUES
            (1, 'correction', 'a', 'a'), (2, 'conversation', 'b', 'b'), (3, 'conversation', 'c', 'c');
        INSERT INTO corrections (session_id, text, result) VALUES
            (1, 'はい', '{"summary": "間違いは見つかりませんでした。自然です。",
            "text": "間違いは見つかりませんでした。"}');
        INSERT INTO conversation_summaries (session_id, result) VALUES
            (2, '{"overview": "間違いは見つかりませんでした。注文しました。"}'), (3, '{"overview": "話しました。"}');
        """,
    )
    with closing(db.connect(db_path)) as conn:
        results = conn.execute("SELECT result FROM corrections UNION ALL SELECT result FROM conversation_summaries")
        assert [json.loads(row["result"]) for row in results] == [
            {"summary": "自然です。", "text": "間違いは見つかりませんでした。"},
            {"overview": "注文しました。", "is_flawless": True},
            {"overview": "話しました。"},
        ]


def test_sessions_and_reports_of_version_12_are_kept(db_path, migrations):
    _migrated(
        db_path,
        migrations,
        12,
        """
        INSERT INTO sessions (id, kind, name, uid) VALUES (1, 'kanji', 'a', 'a');
        INSERT INTO focus_reports (since, title, notification, result, source, facts_hash)
            VALUES ('2026-01-01 10:00:00', 't', 'n', '{"points": []}', 'model', 'h');
        """,
    )
    with closing(db.connect(db_path)) as conn:
        assert [row["name"] for row in conn.execute("SELECT name FROM sessions")] == ["a"]
        assert [row["title"] for row in conn.execute("SELECT title FROM focus_reports")] == ["t"]
        conn.execute("INSERT INTO points (session_id, topic, example, state) VALUES (1, 't', '', 'known')")
        conn.execute("DELETE FROM sessions")
        assert conn.execute("SELECT COUNT(*) FROM points").fetchone()[0] == 0


def test_messages_of_version_13_are_not_misheard(db_path, migrations):
    _migrated(
        db_path,
        migrations,
        13,
        """
        INSERT INTO sessions (id, kind, name, uid) VALUES (1, 'conversation', 'a', 'a');
        INSERT INTO messages (session_id, role, content) VALUES (1, 'user', 'x'), (1, 'assistant', 'y');
        """,
    )
    with closing(db.connect(db_path)) as conn:
        rows = [tuple(row) for row in conn.execute("SELECT content, is_misheard FROM messages ORDER BY id")]
        assert rows == [("x", 0), ("y", 0)]


def test_reports_of_version_7_have_offered_nothing(db_path, migrations):
    _migrated(
        db_path,
        migrations,
        7,
        "INSERT INTO focus_reports (since, title, notification, result, source, facts_hash) "
        "VALUES ('2026-01-01 10:00:00', 't', 'n', '{}', 'model', 'h');",
    )
    with closing(db.connect(db_path)) as conn:
        assert [tuple(row) for row in conn.execute("SELECT title, offered FROM focus_reports")] == [("t", "{}")]


def test_placeholders_of_older_versions_are_removed(existing_db):
    with closing(db.connect(existing_db)) as conn:
        conn.execute("INSERT INTO sessions (id, kind, name) VALUES (6, 'kanji', 'Placeholder')")
        conn.commit()
    db.init_db(existing_db)
    with closing(db.connect(existing_db)) as conn:
        names = dict(conn.execute("SELECT id, name FROM sessions").fetchall())
    assert names == {3: "往人", 4: "Mine", 5: "Café", 6: ""}


def test_new_function_needs_no_migration(existing_db):
    with closing(db.connect(existing_db)) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO sessions (kind, name) VALUES ('listening', 'New function')")
    db.init_db(existing_db)
    with closing(db.connect(existing_db)) as conn:
        conn.execute("INSERT INTO sessions (kind, name, uid) VALUES ('listening', 'New function', 'x')")


def test_backup_holds_the_database_before_the_migration(existing_db):
    with closing(db.connect(existing_db)) as conn:  # an open connection keeps the new row in the WAL file
        conn.execute("INSERT INTO messages (session_id, role, content) VALUES (3, 'user', 'Latest question')")
        conn.commit()
        before = _content(existing_db)
        db.init_db(existing_db)
    backup = db.backup_path(existing_db)
    assert backup.name == "app.db.bak"
    assert _version(backup) == 0
    assert _content(backup) == before


def test_backup_is_only_written_before_a_migration(existing_db, migrations):
    db.init_db(existing_db)
    backup = db.backup_path(existing_db)
    backup.unlink()
    db.init_db(existing_db)
    assert not backup.exists()

    for number in (LATEST + 1, LATEST + 2):  # the next backup replaces the last one
        (migrations / f"{number:04}_next.sql").write_text(f"CREATE TABLE next_{number} (id INTEGER);", encoding="utf-8")
        db.init_db(existing_db)
        assert (_version(existing_db), _version(backup)) == (number, number - 1)


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("DELETE FROM messages; DROP TABLE renders; INSERT INTO missing VALUES (1);", "no such table: missing"),
        ("DELETE FROM sessions WHERE id = 3;", "images, message"),
    ],
    ids=["invalid statement", "rows without their session"],
)
def test_failed_migration_changes_nothing(existing_db, migrations, sql, message):
    before = _content(existing_db), _schema(existing_db)
    (migrations / f"{LATEST + 1:04}_broken.sql").write_text(sql, encoding="utf-8")
    with pytest.raises(db.MigrationError, match=message):
        db.init_db(existing_db)
    assert (_content(existing_db), _schema(existing_db)) == before
    assert _version(existing_db) == 0


def test_no_migration_without_backup(existing_db):
    before = _content(existing_db), _schema(existing_db)
    db.backup_path(existing_db).mkdir()
    with pytest.raises(db.MigrationError, match="app.db.bak"):
        db.init_db(existing_db)
    assert (_content(existing_db), _schema(existing_db)) == before


def test_database_of_a_newer_app_is_rejected(existing_db):
    with closing(db.connect(existing_db)) as conn:
        conn.execute(f"PRAGMA user_version = {LATEST + 1}")
    before = _content(existing_db), _schema(existing_db)
    with pytest.raises(db.MigrationError, match="older than the database"):
        db.init_db(existing_db)
    assert (_content(existing_db), _schema(existing_db)) == before
    assert not db.backup_path(existing_db).exists()


def test_exclusive_reservation(tmp_path):
    path = tmp_path / "lock"
    with db.exclusive(path) as is_first_free, db.exclusive(path) as is_second_free:
        assert (is_first_free, is_second_free) == (True, False)
    with db.exclusive(path) as is_free:
        assert is_free
