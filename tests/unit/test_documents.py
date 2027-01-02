"""Sessions as documents. `conn` and `other` are the databases of two devices, `conn` has one session per function."""

import json
from contextlib import closing

import pytest
from pydantic import ValidationError

from jl_teacher import db
from jl_teacher.images import ImageData, detect_mime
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
from jl_teacher.repository.content_tables import TABLES
from jl_teacher.repository.corrections import CorrectionResult, EditSegment
from jl_teacher.repository.document_format import (
    FORMAT,
    MAX_DOCUMENT_BYTES,
    DocumentError,
    NewerFormatError,
    SessionDocument,
    StoredDocument,
    parse_document,
)
from jl_teacher.repository.documents import (
    find_session,
    missing_images,
    read_document,
    read_image,
    write_document,
)
from jl_teacher.repository.messages import MessageHelp
from jl_teacher.repository.points import point_states, set_state
from jl_teacher.repository.renders import KanjiDetails, KanjiResult, Word
from jl_teacher.repository.sessions import FUNCTIONS, Kind
from jl_teacher.services.impressions import add_photo, add_text
from tests.fakes import ASKED, JPEG, LOOKUP_RESULT, PNG, SUMMARY_RESULT
from tests.fakes import POINT as FOCUS_POINT

KANJI, CORRECTION, CONVERSATION, DICTIONARY, IMPRESSION, PHOTO, POINT = 1, 2, 3, 4, 5, 6, 7
WORD: Word = {"text": "語", "reading": "ゴ"}
DETAILS: KanjiDetails = {"meanings": ["word"], "onyomi": ["ゴ"], "kunyomi": [], "nanori": [], "source": "model"}
RENDER: KanjiResult = {"status": "kanji", "title": "語日", "lines": [[WORD]], "kanji": {"語": DETAILS, "日": DETAILS}}
EDIT: EditSegment = {
    "kind": "error",
    "before": "学校",
    "removed": "",
    "added": "に",
    "after": "",
    "explanation": "「に」",
}
RESULT: CorrectionResult = {
    "segments": [{"kind": "correct", "text": "昨日"}, EDIT],
    "summary": "助詞",
    "intended_meaning": "行った",
}
HELP: MessageHelp = {"translation": "Yes.", "replies": ["いいえ。"], "asked": ASKED}
TIME = "2026-01-01 10:00:00"
POINT_UID = "a" * 32
PNG_IMAGE, JPEG_IMAGE = ImageData(PNG, "image/png"), ImageData(JPEG, "image/jpeg")


def _open(path):
    db.init_db(path)
    return closing(db.connect(path))


@pytest.fixture
def conn(tmp_path):
    with _open(tmp_path / "a.db") as conn:
        for kind in FUNCTIONS:
            sessions.create_session(conn, kind)
        renders.set_render(conn, KANJI, renders.add_image(conn, KANJI, PNG_IMAGE), RENDER)
        attached = [renders.add_image(conn, KANJI, image) for image in (JPEG_IMAGE, PNG_IMAGE)]
        messages.add_message(conn, KANJI, "user", "Question", attached)
        messages.add_message(conn, KANJI, "assistant", "Answer")
        corrections.add_correction(conn, CORRECTION, "昨日学校", RESULT)
        sessions.rename_session(conn, CORRECTION, 'Mine "1" 名前')
        conversations.set_situation(conn, CONVERSATION, "カフェ", "客", "店員")
        messages.add_message(conn, CONVERSATION, "user", "駅に会う")
        last = messages.add_message(conn, CONVERSATION, "assistant", "はい。")
        messages.set_help(conn, last, HELP)
        assert summaries.add_summary(conn, CONVERSATION, SUMMARY_RESULT, last)
        lookups.add_lookup(conn, DICTIONARY, "a bar", LOOKUP_RESULT)
        add_text(conn, "お先に", "voice", "office")
        add_photo(conn, PNG_IMAGE, "poster")
        renders.set_render(conn, PHOTO, renders.add_image(conn, PHOTO, JPEG_IMAGE), {"status": "read", "content": "駅"})
        set_state(conn, POINT_UID, FOCUS_POINT, "known")
        conn.execute("UPDATE messages SET created_at = '2026-01-01 10:00:00'")
        conn.commit()
        yield conn


@pytest.fixture
def other(tmp_path):
    with _open(tmp_path / "b.db") as conn:
        for _ in range(5):  # other local ids than on the first device
            sessions.delete_session(conn, sessions.create_session(conn, Kind.KANJI))
        yield conn


def _document(conn, session_id):
    document = read_document(conn, session_id)
    assert document
    return document


def _image(conn, uid, sha):
    data = read_image(conn, uid, sha)
    assert data
    return ImageData(data, detect_mime(data) or "")


def _move(source, target, session_id):
    """Write a session of `source` to `target` as another device does. Returns the local id there."""
    document = _document(source, session_id)
    stored = parse_document(StoredDocument(format=FORMAT, history=[], session=document).to_bytes()).session
    images = {sha: _image(source, stored.uid, sha) for sha in missing_images(target, stored)}
    return write_document(target, stored, images)


def _rows(conn, session_id):
    """Everything that is stored for a session, without local ids."""
    return {
        "session": {**(sessions.get_session(conn, session_id) or {}), "id": None},
        "render": {**(renders.get_render(conn, session_id) or {}), "image_id": None},
        "correction": corrections.get_correction(conn, session_id),
        "situation": conversations.get_situation(conn, session_id),
        "summary": summaries.get_summary(conn, session_id),
        "lookup": lookups.get_lookup(conn, session_id),
        "impression": impressions.get_impression(conn, session_id),
        "point": [
            tuple(row)
            for row in conn.execute("SELECT topic, example, state FROM points WHERE session_id = ?", (session_id,))
        ],
        "messages": [
            (
                row["role"],
                row["content"],
                row["help"],
                row["is_misheard"],
                [renders.get_image(conn, session_id, image) for image in row["image_ids"]],
            )
            for row in messages.list_messages(conn, session_id)
        ],
    }


@pytest.mark.parametrize("name", TABLES)
def test_model_has_all_columns(conn, name):
    table, model = TABLES[name]
    columns = [row["name"] for row in conn.execute("SELECT name FROM pragma_table_info(?)", (table,))]
    assert sorted(columns) == sorted(["session_id", *model.model_fields])


@pytest.mark.parametrize(
    ("session_id", "change"),
    [
        (CORRECTION, "UPDATE corrections SET text = 'other'"),
        (CORRECTION, "UPDATE corrections SET result = json_set(result, '$.segments[1].is_rejected', json('true'))"),
        (CORRECTION, "DELETE FROM corrections"),
        (CONVERSATION, "UPDATE messages SET is_misheard = 1 WHERE role = 'user'"),
        (DICTIONARY, "UPDATE lookups SET result = json_set(result, '$.entries[0].is_rejected', json('true'))"),
        (CONVERSATION, "UPDATE conversations SET partner_role = 'other'"),
        (CONVERSATION, "DELETE FROM conversations"),
        (CONVERSATION, "UPDATE conversation_summaries SET result = replace(result, '駅', '店')"),
        (CONVERSATION, "DELETE FROM conversation_summaries"),
        (DICTIONARY, "UPDATE lookups SET query = 'other'"),
        (DICTIONARY, "DELETE FROM lookups"),
        (IMPRESSION, "UPDATE impressions SET note = 'other', revision = 2"),
        (CONVERSATION, "UPDATE messages SET help = NULL"),
        (POINT, "UPDATE points SET state = 'open'"),
    ],
)
def test_changed_content_is_replaced(conn, other, session_id, change):
    new_id = _move(conn, other, session_id)
    before = _rows(other, new_id)
    conn.execute(change)
    assert _move(conn, other, session_id) == new_id
    assert _rows(other, new_id) == _rows(conn, session_id) != before


@pytest.mark.parametrize("session_id", list(range(1, POINT + 1)))
def test_round_trip(conn, other, session_id):
    new_id = _move(conn, other, session_id)
    assert new_id > 5
    assert _rows(other, new_id) == _rows(conn, session_id)
    document = _document(conn, session_id)
    assert _document(other, new_id).content_hash() == document.content_hash()
    assert find_session(other, document.uid) == new_id
    if session_id == KANJI:
        assert list(renders.get_render(other, new_id)["result"]["kanji"]) == ["語", "日"]


def test_missing_session(conn):
    assert read_document(conn, 99) is None
    assert find_session(conn, "x") is None
    assert read_image(conn, "x", "0" * 64) is None


def test_every_change_gives_another_hash(conn):
    hashes = {_document(conn, KANJI).content_hash()}
    for change in (
        "UPDATE sessions SET name = 'x', name_source = 'user' WHERE id = 1",
        "UPDATE sessions SET updated_at = '2030-01-01 10:00:00' WHERE id = 1",
        "UPDATE messages SET content = 'x' WHERE role = 'assistant'",
        "UPDATE message_images SET position = 5 WHERE position = 0",
        "DELETE FROM message_images WHERE position = 1",
        "UPDATE renders SET result = replace(result, 'word', 'other')",
        "DELETE FROM renders",
    ):
        conn.execute(change)
        hashes.add(_document(conn, KANJI).content_hash())
    assert len(hashes) == 8


def test_unchanged_messages_and_images_keep_their_ids(conn, other):
    new_id = _move(conn, other, KANJI)
    before = messages.list_messages(other, new_id)
    render = renders.get_render(other, new_id)
    messages.add_message(conn, KANJI, "user", "Next question", [renders.add_image(conn, KANJI, JPEG_IMAGE)])
    assert missing_images(other, _document(conn, KANJI)) == set()
    assert _move(conn, other, KANJI) == new_id
    after = messages.list_messages(other, new_id)
    assert after[:2] == before
    assert after[2]["image_ids"] == before[0]["image_ids"][:1]
    assert renders.get_render(other, new_id) == render


def test_removed_content_is_removed(conn, other):
    new_id = _move(conn, other, KANJI)
    conn.execute("DELETE FROM messages")
    renders.set_render(conn, KANJI, renders.add_image(conn, KANJI, JPEG_IMAGE), RENDER)
    conn.execute("DELETE FROM images WHERE id NOT IN (SELECT image_id FROM renders)")
    _move(conn, other, KANJI)
    assert _rows(other, new_id) == _rows(conn, KANJI)
    assert other.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 1


def test_replacing_a_restored_render_keeps_the_attachments(conn, other):
    new_id = _move(conn, other, KANJI)
    renders.set_render(other, new_id, renders.add_image(other, new_id, JPEG_IMAGE), RENDER)
    assert len(messages.list_messages(other, new_id)[0]["image_ids"]) == 2


def test_missing_image_is_an_error(conn, other):
    with pytest.raises(DocumentError, match="image"):
        write_document(other, _document(conn, KANJI), {})


def test_other_function_is_an_error(conn):
    document = _document(conn, KANJI).model_copy(update={"kind": Kind.CORRECTION})
    with pytest.raises(DocumentError, match="another function"):
        write_document(conn, document, {})


def test_invalid_content_of_the_database_is_an_error(conn):
    conn.execute("UPDATE corrections SET result = '{}'")
    with pytest.raises(DocumentError, match="Session 2"):
        read_document(conn, CORRECTION)


def _stored(conn, session_id=KANJI):
    return json.loads(StoredDocument(format=FORMAT, history=["0" * 32], session=_document(conn, session_id)).to_bytes())


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("format",), 0),
        (("format",), "1"),
        (("extra",), 1),
        (("history",), ["../x"]),
        (("session",), None),
        (("session", "uid"), "../../x"),
        (("session", "uid"), "x\n"),
        (("session", "uid"), "x" * 65),
        (("session", "kind"), "unknown"),
        (("session", "name"), 5),
        (("session", "name_source"), "other"),
        (("session", "updated_at"), "9999"),
        (("session", "messages", 0, "role"), "system"),
        (("session", "messages", 0, "content"), "\ud800"),
        (("session", "messages", 0, "images"), ["x"]),
        (("session", "messages", 0, "help"), {"replies": "x"}),
        (("session", "messages", 0, "help"), {"asked": {**ASKED, "chosen": len(ASKED["suggestions"])}}),
        (("session", "messages", 0, "help"), {"asked": {**ASKED, "suggestions": [], "chosen": None}}),
        (("session", "render", "image"), "x"),
        (("session", "render", "result"), {"status": "kanji"}),
        (("session", "render", "result", "lines"), "x"),
        (("session", "render", "result"), []),
        (("session", "correction"), {"text": "x", "result": {}, "created_at": "2026-01-01 10:00:00"}),
        (("session", "situation"), {"scenario": "x"}),
        (("session", "summary"), {"result": {"overview": "x"}, "created_at": "2026-01-01 10:00:00"}),
        (("session", "lookup"), {"query": "x", "result": {"entries": []}, "created_at": "2026-01-01 10:00:00"}),
    ],
)
def test_changed_documents_are_rejected(conn, path, value):
    content = _stored(conn)
    parse_document(json.dumps(content).encode())
    part = content
    for key in path[:-1]:
        part = part[key]
    part[path[-1]] = value
    with pytest.raises(DocumentError) as error:
        parse_document(json.dumps(content).encode())
    assert not isinstance(error.value, NewerFormatError)


@pytest.mark.parametrize(
    "data",
    [b"", b"\xff", b"[]", b"5", b"{", b"[" * 100_000, b" " * (MAX_DOCUMENT_BYTES + 1)],
    ids=["empty", "binary", "list", "number", "open", "deep", "large"],
)
def test_other_files_are_rejected(data):
    with pytest.raises(DocumentError):
        parse_document(data)


def test_document_of_the_first_format_is_readable(conn):
    content = {**_stored(conn, CORRECTION), "format": 1}
    assert parse_document(json.dumps(content).encode()).session == _document(conn, CORRECTION)


def test_help_is_only_part_of_messages_that_have_it(conn):
    without, with_help = _document(conn, CONVERSATION).model_dump(mode="json")["messages"]
    assert "help" not in without
    assert with_help["help"] == HELP


def test_newer_format_is_recognized():
    with pytest.raises(NewerFormatError):
        parse_document(json.dumps({"format": FORMAT + 1, "anything": "new"}).encode())


@pytest.mark.parametrize(
    ("session_id", "changes"),
    [
        (IMPRESSION, {"impression": None}),
        (IMPRESSION, {"kind": "kanji"}),
        (KANJI, {"kind": "impression"}),
        (PHOTO, {"render": None}),
        (PHOTO, {"kind": "kanji", "impression": None}),
        (PHOTO, {"impression": {"source": "text", "text": "", "note": "", "revision": 1, "created_at": TIME}}),
        (IMPRESSION, {"impression": {"source": "photo", "text": "", "note": "", "revision": 1, "created_at": TIME}}),
        (IMPRESSION, {"impression": {"source": "text", "text": "", "note": "", "revision": 1, "created_at": TIME}}),
        (IMPRESSION, {"impression": {"source": "text", "text": "x", "note": "", "revision": 0, "created_at": TIME}}),
        (PHOTO, {"render": {"image": PNG_IMAGE.sha256, "result": {"status": "unread"}, "created_at": TIME}}),
    ],
)
def test_impressions_fit_their_kind(conn, session_id, changes):
    content = _document(conn, session_id).model_dump(mode="json") | changes
    data = json.dumps({"format": 1, "history": [], "session": content}).encode()
    with pytest.raises(DocumentError):
        parse_document(data)


@pytest.mark.parametrize(("session_id", "changes"), [(POINT, {"point": None}), (KANJI, {"kind": "point"})])
def test_points_fit_their_kind(conn, session_id, changes):
    content = _document(conn, session_id).model_dump(mode="json") | changes
    with pytest.raises(ValidationError, match="The point does not fit"):
        SessionDocument.model_validate_json(json.dumps(content))


def test_only_points_have_the_field_of_points(conn):
    """Documents of other sessions have no such field, so that their hash stays the same."""
    assert "point" in _stored(conn, POINT)["session"]
    assert "point" not in _stored(conn, KANJI)["session"]


def test_state_of_a_point_reaches_the_other_device(conn, other):
    _move(conn, other, POINT)
    assert point_states(other, [POINT_UID, "b" * 32]) == {POINT_UID: "known"}


@pytest.mark.parametrize("changes", [{"kind": "kanji"}, {"messages": []}])
def test_only_conversations_with_messages_have_a_summary(conn, changes):
    content = _document(conn, CONVERSATION).model_dump(mode="json")
    SessionDocument.model_validate_json(json.dumps(content))
    with pytest.raises(ValidationError, match="The summary does not fit"):
        SessionDocument.model_validate_json(json.dumps(content | changes))


def test_summary_is_only_part_of_closed_conversations(conn):
    """Older documents have no such field, and their hash must stay the same."""
    assert "summary" in _stored(conn, CONVERSATION)["session"]
    closed = _document(conn, CONVERSATION).content_hash()
    summaries.delete_summary(conn, CONVERSATION)
    content = _stored(conn, CONVERSATION)
    assert "summary" not in content["session"]
    assert parse_document(json.dumps(content).encode()).session == _document(conn, CONVERSATION)
    assert _document(conn, CONVERSATION).content_hash() != closed


def test_only_sessions_without_a_name_have_an_empty_one(conn):
    session = _stored(conn)["session"]
    older = SessionDocument.model_validate_json(json.dumps(session | {"name_source": "default", "name": "Placeholder"}))
    assert older.name == ""
    with pytest.raises(ValidationError, match="The name is empty"):
        SessionDocument.model_validate_json(json.dumps(session | {"name_source": "user", "name": ""}))
