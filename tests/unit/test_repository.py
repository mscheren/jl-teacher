from jl_teacher.images import validate_image
from jl_teacher.repository import conversations, messages, renders, sessions
from jl_teacher.repository.sessions import Kind
from tests.fakes import JPEG, PNG


def _image(data=PNG):
    return validate_image(data, 10_000)


def test_session_lifecycle(conn):
    first = sessions.create_session(conn, Kind.KANJI)
    second = sessions.create_session(conn, Kind.KANJI)
    session = sessions.get_session(conn, first)
    assert session["name"] == sessions.DEFAULT_NAMES[Kind.KANJI]
    assert session["name_source"] == "default"
    assert session["kind"] == "kanji"
    assert [p["id"] for p in sessions.list_sessions(conn, Kind.KANJI)] == [second, first]

    assert sessions.rename_session(conn, first, "Renamed")
    assert sessions.get_session(conn, first)["name_source"] == "user"
    assert not sessions.needs_name(conn, first)
    assert sessions.needs_name(conn, second)

    assert sessions.delete_session(conn, first)
    assert sessions.get_session(conn, first) is None
    assert not sessions.delete_session(conn, first)
    assert not sessions.rename_session(conn, first, "x")
    assert not sessions.needs_name(conn, first)


def test_rows_have_the_keys_of_their_types(conn):
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    conversations.set_situation(conn, session_id, "ラーメン屋で食事する", "客", "店員")
    assert sessions.get_session(conn, session_id).keys() == sessions.Session.__annotations__.keys()
    assert conversations.get_situation(conn, session_id).keys() == conversations.Situation.__annotations__.keys()


def test_ids_of_deleted_sessions_are_not_used_again(conn):
    conn.execute("INSERT INTO sessions (id, kind, name) VALUES (7, 'kanji', 'Older database without session_ids')")
    created = sessions.create_session(conn, Kind.CONVERSATION)
    sessions.delete_session(conn, created)
    assert (created, sessions.create_session(conn, Kind.KANJI)) == (8, 9)


def test_sessions_are_listed_by_kind(conn):
    ids = {kind: sessions.create_session(conn, kind) for kind in Kind}
    for kind, session_id in ids.items():
        assert [(s["id"], s["kind"]) for s in sessions.list_sessions(conn, kind)] == [(session_id, kind)]
        assert sessions.get_session(conn, session_id)["name"] == sessions.DEFAULT_NAMES[kind]


def test_changed_session_moves_to_the_top(conn):
    first = sessions.create_session(conn, Kind.KANJI)
    second = sessions.create_session(conn, Kind.KANJI)
    conn.execute("UPDATE sessions SET updated_at = '2026-01-01 00:00:00'")
    sessions.touch_session(conn, first)
    assert [s["id"] for s in sessions.list_sessions(conn, Kind.KANJI)] == [first, second]


def test_images_are_scoped_to_their_session(conn):
    session_a = sessions.create_session(conn, Kind.KANJI)
    session_b = sessions.create_session(conn, Kind.KANJI)
    image_id = renders.add_image(conn, session_a, _image())
    assert renders.get_image(conn, session_a, image_id).data == PNG
    assert renders.get_image(conn, session_b, image_id) is None


def test_set_render_replaces_and_deletes_previous_image(conn):
    session_id = sessions.create_session(conn, Kind.KANJI)
    old_image = renders.add_image(conn, session_id, _image())
    renders.set_render(conn, session_id, old_image, {"status": "no_kanji"})  # type: ignore[arg-type]  # shortened

    new_image = renders.add_image(conn, session_id, _image(JPEG))
    renders.set_render(conn, session_id, new_image, {"status": "kanji"})  # type: ignore[arg-type]  # shortened
    assert renders.get_render(conn, session_id) == {
        "image_id": new_image,
        "sha256": _image(JPEG).sha256,
        "result": {"status": "kanji"},
    }
    assert renders.get_image(conn, session_id, old_image) is None
    assert conn.execute("SELECT COUNT(*) FROM renders").fetchone()[0] == 1


def test_messages_with_attachments_and_limit(conn):
    session_id = sessions.create_session(conn, Kind.KANJI)
    image_ids = [renders.add_image(conn, session_id, _image()), renders.add_image(conn, session_id, _image(JPEG))]
    first = messages.add_message(conn, session_id, "user", "Question", image_ids)
    messages.add_message(conn, session_id, "assistant", "Answer")
    third = messages.add_message(conn, session_id, "user", "Follow-up")

    history = messages.list_messages(conn, session_id)
    assert [m["content"] for m in history] == ["Question", "Answer", "Follow-up"]
    assert history[0]["image_ids"] == image_ids
    assert history[1]["image_ids"] == []
    assert [m["id"] for m in messages.list_messages(conn, session_id, limit=1)] == [third]
    assert messages.get_message(conn, session_id, first)["image_ids"] == image_ids
    assert messages.get_message(conn, session_id + 1, first) is None
    assert messages.list_messages(conn, session_id + 1) == []


def test_delete_session_cascades(conn):
    session_id = sessions.create_session(conn, Kind.KANJI)
    image_id = renders.add_image(conn, session_id, _image())
    renders.set_render(conn, session_id, image_id, {"status": "no_kanji"})  # type: ignore[arg-type]  # shortened
    messages.add_message(conn, session_id, "user", "Hi", [image_id])
    sessions.delete_session(conn, session_id)
    for table in ("images", "renders", "messages", "message_images"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608 - test constant
