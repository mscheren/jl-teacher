"""Export and import of sessions between two databases. `file` is an export with one session per function."""

import shutil
import sqlite3
from contextlib import closing

import pytest

from jl_teacher import db
from jl_teacher.images import ImageData
from jl_teacher.repository import (
    conversations,
    corrections,
    impressions,
    lookups,
    messages,
    renders,
    sessions,
    summaries,
)
from jl_teacher.repository.corrections import CorrectionResult
from jl_teacher.repository.focus import FocusPoint
from jl_teacher.repository.points import point_states, set_state
from jl_teacher.repository.sessions import FUNCTIONS, Kind
from jl_teacher.repository.transfer import (
    NEWER_VERSION,
    NOT_AN_EXPORT,
    TransferError,
    export_sessions,
    import_sessions,
)
from jl_teacher.services.impressions import add_photo
from tests.fakes import JPEG, LOOKUP_RESULT, PNG, SUMMARY_RESULT

CORRECTION: CorrectionResult = {"segments": [], "summary": "", "intended_meaning": ""}


def _fill(path, day):
    """Add one session per function, created on the given day."""
    db.init_db(path)
    with closing(db.connect(path)) as conn:
        kanji, correction, conversation, dictionary = (sessions.create_session(conn, kind) for kind in FUNCTIONS)
        image = renders.add_image(conn, kanji, ImageData(PNG, "image/png"))
        renders.set_render(conn, kanji, image, {"status": "no_kanji", "title": f"Day {day}"})
        attachment = renders.add_image(conn, kanji, ImageData(JPEG, "image/jpeg"))
        messages.add_message(conn, kanji, "user", f"Question {day}", [attachment, image])
        messages.add_message(conn, kanji, "assistant", "Answer")
        corrections.add_correction(conn, correction, f"text {day}", CORRECTION)
        conversations.set_situation(conn, conversation, f"Café {day}", "Guest", "Waiter")
        last = messages.add_message(conn, conversation, "user", "駅に会う")
        summaries.add_summary(conn, conversation, SUMMARY_RESULT, last)
        lookups.add_lookup(conn, dictionary, f"bar {day}", LOOKUP_RESULT)
        add_photo(conn, ImageData(PNG, "image/png"), f"note {day}")
        time = f"2026-01-0{day} 10:00:00"
        conn.execute("UPDATE sessions SET created_at = ?, updated_at = ? WHERE created_at > '2026-02'", (time, time))
        conn.commit()
    return path


def _summary(path):
    """The content of every session without ids, newest first."""
    with closing(db.connect(path)) as conn:
        result = []
        for row in conn.execute("SELECT * FROM sessions ORDER BY created_at DESC, kind").fetchall():
            session_id = row["id"]
            render = renders.get_render(conn, session_id)
            correction = corrections.get_correction(conn, session_id)
            images = [
                [renders.get_image(conn, session_id, image_id) for image_id in message["image_ids"]]
                for message in messages.list_messages(conn, session_id)
            ]
            result.append(
                (
                    *tuple(row)[1:],
                    render and (render["result"], renders.get_image(conn, session_id, render["image_id"])),
                    [(message["role"], message["content"]) for message in messages.list_messages(conn, session_id)],
                    images,
                    correction and correction["text"],
                    conversations.get_situation(conn, session_id),
                    summaries.get_summary(conn, session_id),
                    lookups.get_lookup(conn, session_id),
                    impressions.get_impression(conn, session_id),
                )
            )
        return result


@pytest.fixture
def file(tmp_path):
    target = tmp_path / "export.db"
    export_sessions(_fill(tmp_path / "other.db", day=1), target)
    return target


@pytest.fixture
def own(tmp_path):
    return _fill(tmp_path / "app.db", day=2)


def test_export_contains_everything(file, tmp_path):
    assert _summary(file) == _summary(tmp_path / "other.db")
    assert len(_summary(file)) == 5


def test_export_contains_no_space_of_deleted_content(own, tmp_path):
    with closing(db.connect(own)) as conn:
        renders.add_image(conn, 1, ImageData(PNG.ljust(500_000), "image/png"))
        conn.execute("DELETE FROM sessions WHERE id = 1")
        conn.commit()
    export_sessions(own, tmp_path / "export.db")
    assert (tmp_path / "export.db").stat().st_size < 500_000


def test_export_contains_no_state_of_the_sync(own, tmp_path):
    with closing(db.connect(own)) as conn:
        conn.execute("INSERT INTO sync_state VALUES ('uid', 'version', 'hash', '[]')")
        conn.execute("INSERT INTO sync_meta VALUES (1, 'folder:/home/somebody', NULL)")
        conn.commit()
    path = tmp_path / "export.db"
    export_sessions(own, path)
    with closing(db.connect(path)) as conn:
        for table in ("sync_state", "sync_meta"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    assert b"somebody" not in path.read_bytes()


def test_import_adds_sessions(own, file):
    expected = [*_summary(own), *_summary(file)]
    assert import_sessions(own, file) == {"added": 5, "skipped": 0}
    assert _summary(own) == expected
    with closing(db.connect(own)) as conn:
        new = sessions.create_session(conn, Kind.KANJI)
        assert new == 11  # the ids of the imported sessions count as given out


def test_import_into_an_empty_database(file, tmp_path):
    path = tmp_path / "new.db"
    db.init_db(path)
    expected = _summary(file)
    assert import_sessions(path, file) == {"added": 5, "skipped": 0}
    assert _summary(path) == expected


def test_points_are_imported_but_not_counted(own, file):
    point: FocusPoint = {"topic": "に", "reason": "", "example": "", "exercise": "", "sessions": []}
    with closing(db.connect(file)) as conn:
        set_state(conn, "a" * 32, point, "known")
        conn.commit()
    assert import_sessions(own, file) == {"added": 5, "skipped": 0}
    with closing(db.connect(own)) as conn:
        assert point_states(conn, ["a" * 32]) == {"a" * 32: "known"}


def test_existing_sessions_are_skipped(own, file, tmp_path):
    copy = shutil.copy(file, tmp_path / "copy.db")
    import_sessions(own, file)
    with closing(db.connect(own)) as conn:
        conn.execute("UPDATE sessions SET name = 'Mine', name_source = 'user' WHERE kind = 'kanji'")
        conn.execute("DELETE FROM sessions WHERE kind = 'correction' AND created_at < '2026-01-02'")
        conn.commit()
    assert import_sessions(own, copy) == {"added": 1, "skipped": 4}
    assert [row[:2] for row in _summary(own)] == [
        ("conversation", ""),
        ("correction", ""),
        ("dictionary", ""),
        ("impression", ""),
        ("kanji", "Mine"),
    ] * 2


def test_file_of_version_1_0_0_is_updated(own, tmp_path):
    path = tmp_path / "old.db"
    with closing(db.connect(path)) as conn:
        conn.executescript((db.MIGRATIONS_DIR / "0001_initial.sql").read_text(encoding="utf-8"))
        conn.execute("INSERT INTO sessions (id, kind, name, name_source) VALUES (9, 'kanji', 'Old', 'user')")
        conn.commit()
    assert import_sessions(own, path) == {"added": 1, "skipped": 0}
    assert "Old" in [row[1] for row in _summary(own)]


def test_sessions_moved_before_the_uids_existed_are_recognized(tmp_path):
    paths = [tmp_path / "phone.db", tmp_path / "export.db"]
    for path, ids in zip(paths, ((5, 6, 7), (1, 2, 3)), strict=True):
        with closing(db.connect(path)) as conn:
            conn.executescript((db.MIGRATIONS_DIR / "0001_initial.sql").read_text(encoding="utf-8"))
            time = "2026-01-01 10:00:00"
            for session_id, kind in zip(ids, ("kanji", "kanji", "correction"), strict=True):
                conn.execute(
                    "INSERT INTO sessions (id, kind, name, created_at) VALUES (?, ?, 'Old', ?)",
                    (session_id, kind, time),
                )
            conn.commit()
    db.init_db(paths[0])
    assert import_sessions(*paths) == {"added": 0, "skipped": 3}


def test_file_with_an_older_structure_is_updated(own, file, tmp_path, monkeypatch):
    migrations = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, migrations)
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)
    sql = "ALTER TABLE messages ADD COLUMN note TEXT NOT NULL DEFAULT '';"
    (migrations / f"{db.latest_version() + 1:04}_note.sql").write_text(sql, encoding="utf-8")
    db.init_db(own)
    assert import_sessions(own, file) == {"added": 5, "skipped": 0}


def _reject(own, file, text=NOT_AN_EXPORT):
    before = _summary(own)
    with pytest.raises(TransferError) as error:
        import_sessions(own, file)
    assert error.value.text == text
    assert _summary(own) == before


@pytest.mark.parametrize(
    "content", [b"", b"text", b"SQLite format 3\x00" + b"\xff" * 5000], ids=["empty", "text", "db"]
)
def test_other_files_are_rejected(own, tmp_path, content):
    path = tmp_path / "file"
    path.write_bytes(content)
    _reject(own, path)


def test_truncated_file_is_rejected(own, file):
    data = file.read_bytes()
    file.write_bytes(data[: len(data) // 2])
    _reject(own, file)


def test_database_of_another_app_is_rejected(own, tmp_path):
    path = tmp_path / "other_app.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("CREATE TABLE notes (id INTEGER); INSERT INTO notes VALUES (1);")
    _reject(own, path)


def _nested(depth):
    """Adds an unknown key with lists within lists to a correction."""
    value = "[" * depth + "]" * depth
    return f"UPDATE corrections SET result = json_set(result, '$.x', json('{value}'))"  # noqa: S608


@pytest.mark.parametrize(
    ("change", "text"),
    [
        (f"PRAGMA user_version = {db.latest_version() + 1}", NEWER_VERSION),
        ("CREATE TRIGGER t AFTER INSERT ON images BEGIN DELETE FROM sessions; END", NOT_AN_EXPORT),
        ("CREATE VIEW v AS SELECT 1", NOT_AN_EXPORT),
        ("ALTER TABLE messages RENAME COLUMN content TO other", NOT_AN_EXPORT),
        ("DROP TABLE conversations", NOT_AN_EXPORT),
        ("UPDATE sessions SET kind = 'unknown'", NOT_AN_EXPORT),
        ("UPDATE sessions SET uid = '../' || id", NOT_AN_EXPORT),
        ("UPDATE sessions SET uid = 'A' || id", NOT_AN_EXPORT),
        ("UPDATE sessions SET uid = replace(uid, 'a', '') || printf('%064d', id)", NOT_AN_EXPORT),
        ("UPDATE images SET data = CAST('<script>' AS BLOB)", NOT_AN_EXPORT),
        ("UPDATE renders SET result = '{'", NOT_AN_EXPORT),
        ('UPDATE renders SET result = \'{"status": "kanji"}\'', NOT_AN_EXPORT),
        ("UPDATE corrections SET result = '[]'", NOT_AN_EXPORT),
        ("UPDATE corrections SET result = '{}'", NOT_AN_EXPORT),
        ("UPDATE lookups SET result = '{}'", NOT_AN_EXPORT),
        ("UPDATE conversation_summaries SET result = '{}'", NOT_AN_EXPORT),
        ("UPDATE conversation_summaries SET session_id = 1", NOT_AN_EXPORT),
        ("UPDATE lookups SET result = '{\"entries\": []}'", NOT_AN_EXPORT),
        ("UPDATE lookups SET created_at = 5", NOT_AN_EXPORT),
        ("UPDATE impressions SET created_at = 5", NOT_AN_EXPORT),
        ("UPDATE impressions SET source = 'text'", NOT_AN_EXPORT),
        ("UPDATE impressions SET note = CAST('a' AS BLOB)", NOT_AN_EXPORT),
        ("UPDATE impressions SET text = CAST(x'ff' AS TEXT)", NOT_AN_EXPORT),
        ("UPDATE impressions SET revision = 1.5", NOT_AN_EXPORT),
        ("UPDATE impressions SET revision = 'abc'", NOT_AN_EXPORT),
        ("UPDATE impressions SET revision = 2147483648", NOT_AN_EXPORT),
        ("UPDATE sessions SET name = CAST('a' AS BLOB)", NOT_AN_EXPORT),
        ("UPDATE lookups SET query = CAST(x'ff' AS TEXT)", NOT_AN_EXPORT),
        ("UPDATE messages SET content = CAST('a' AS BLOB)", NOT_AN_EXPORT),
        ("UPDATE corrections SET text = CAST('a' AS BLOB)", NOT_AN_EXPORT),
        ("UPDATE conversations SET scenario = CAST('a' AS BLOB)", NOT_AN_EXPORT),
        ("DELETE FROM impressions", NOT_AN_EXPORT),
        ("DELETE FROM renders WHERE session_id = 5", NOT_AN_EXPORT),
        ("UPDATE sessions SET kind = 'impression' WHERE kind = 'correction'", NOT_AN_EXPORT),
        ('UPDATE renders SET result = \'{"status": "unread"}\'', NOT_AN_EXPORT),
        ("UPDATE sessions SET updated_at = 'tomorrow'", NOT_AN_EXPORT),
        ("UPDATE messages SET created_at = 5", NOT_AN_EXPORT),
        ("UPDATE messages SET session_id = 99", NOT_AN_EXPORT),
        ("UPDATE images SET data = CAST(data || 'x' AS BLOB)", NOT_AN_EXPORT),
        ("UPDATE images SET data = 1000000000000", NOT_AN_EXPORT),
        ("UPDATE images SET session_id = 2", NOT_AN_EXPORT),
        ("UPDATE renders SET result = '" + "[" * 100_000 + "'", NOT_AN_EXPORT),
        # other devices could not read these sessions
        (_nested(230), NOT_AN_EXPORT),
        (_nested(400), NOT_AN_EXPORT),
        ('UPDATE corrections SET result = replace(result, \'"summary": "\', \'"summary": "\\ud800\')', NOT_AN_EXPORT),
    ],
)
def test_changed_files_are_rejected(own, file, change, text):
    with closing(sqlite3.connect(file)) as conn:
        conn.execute(change)
        conn.commit()
    _reject(own, file, text)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE images SET mime = 'text/html'",
        # the app uses the last one of two equal keys, SQLite the first one
        'UPDATE renders SET result = \'{"status": "read", "content": "", "status": "unread"}\' WHERE session_id = 5',
        "UPDATE messages SET id = 9223372036854775807 WHERE role = 'assistant'",
    ],
    ids=["mime", "key", "id"],
)
def test_harmless_changes_are_repaired(own, file, change):
    with closing(sqlite3.connect(file)) as conn:
        conn.execute(change)
        conn.commit()
    import_sessions(own, file)
    with closing(db.connect(own)) as conn:
        assert {row[0] for row in conn.execute("SELECT DISTINCT mime FROM images")} == {"image/png", "image/jpeg"}
        assert conn.execute("SELECT max(id) FROM messages").fetchone()[0] == 6
        statuses = [row[0] for row in conn.execute("SELECT json_extract(result, '$.status') FROM renders ORDER BY 1")]
        assert statuses == ["no_kanji", "no_kanji", "unread", "unread"]


def test_existing_sessions_are_never_changed(own, tmp_path):
    copy = shutil.copy(own, tmp_path / "copy.db")
    before = _summary(own)
    with closing(sqlite3.connect(copy)) as conn:
        conn.execute("UPDATE sessions SET name = 'Other', updated_at = '2027-01-01 10:00:00'")
        conn.execute("UPDATE corrections SET text = 'other'")
        conn.commit()
    assert import_sessions(own, copy) == {"added": 0, "skipped": 5}
    assert _summary(own) == before


def _rebuild(file, old, new):
    """Replace a part of the definition of the table for sessions."""
    with closing(sqlite3.connect(file)) as conn:
        (sql,) = conn.execute("SELECT sql FROM sqlite_schema WHERE name = 'sessions'").fetchone()
        assert old in sql
        conn.executescript("PRAGMA legacy_alter_table = ON; ALTER TABLE sessions RENAME TO old;")
        conn.execute(sql.replace(old, new))
        conn.executescript("INSERT INTO sessions SELECT * FROM old; DROP TABLE old;")


@pytest.mark.parametrize(
    ("old", "new", "change"),
    [
        ("UNIQUE", "", "UPDATE sessions SET uid = 'a'"),
        (
            "id INTEGER PRIMARY KEY",
            "id TEXT PRIMARY KEY",
            "INSERT INTO sessions (id, kind, name, uid) VALUES (CAST(x'53656372657420ff' AS TEXT), 'kanji', 'a', 'a')",
        ),
    ],
    ids=["repeated", "id"],
)
def test_changed_tables_are_rejected(own, file, caplog, old, new, change):
    _rebuild(file, old, new)
    with closing(sqlite3.connect(file)) as conn:
        conn.execute(change)
        conn.commit()
    _reject(own, file)
    assert "Import rejected" in caplog.text
    assert "Secret" not in caplog.text


@pytest.mark.parametrize("value", ["CAST(x'53656372657420ff' AS TEXT)", "CAST('Secret' AS BLOB)"])
def test_log_contains_no_content(own, file, caplog, value):
    with closing(sqlite3.connect(file)) as conn:
        conn.execute(f"UPDATE messages SET content = {value}")  # noqa: S608
        conn.commit()
    _reject(own, file)
    assert "Import rejected" in caplog.text
    assert "Secret" not in caplog.text
