"""Reading of the photos of impressions, before a report and on request."""

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.images import ImageData
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError, QuotaError
from jl_teacher.llm.schemas.impression import PhotoReading
from jl_teacher.repository import impressions, renders, sessions
from jl_teacher.services.impressions import MAX_TEXT_LENGTH, add_photo, add_text, change
from jl_teacher.services.photo_reading import READING_LOCK, read_before_focus, read_photo
from tests.errors import raises
from tests.fakes import PNG, FakeLLMClient, photo_reading


@pytest.fixture
def photo(conn) -> int:
    session_id = add_photo(conn, ImageData(PNG, "image/png"), "at the station")
    conn.commit()
    return session_id


def _read(conn, settings, session_id, **values):
    """Text, content and name after reading a photo with this answer."""
    llm = FakeLLMClient({PhotoReading: lambda: photo_reading(**values)})
    assert read_photo(conn, Assistant(llm, settings), session_id)
    impression, render = impressions.get_impression(conn, session_id), renders.get_render(conn, session_id)
    assert impression and render and render["result"]["status"] == "read"
    session = sessions.get_session(conn, session_id)
    assert session
    return impression["text"], render["result"]["content"], session["name"]


def test_photo_is_read_once(conn, settings, photo):
    expected = ("なつまつり\n8月3日", "夏祭りのお知らせです。", "夏祭りのポスター")
    assert _read(conn, settings, photo) == expected
    impression = impressions.get_impression(conn, photo)
    assert impression and (impression["note"], impression["revision"]) == ("at the station", 1)
    llm = FakeLLMClient()
    assert not read_photo(conn, Assistant(llm, settings), photo)
    assert llm.calls == []


def test_photo_without_text(conn, settings, photo):
    text, content, name = _read(conn, settings, photo, lines=[" "], title="自転車", content="赤い自転車です。")
    assert (text, content, name) == ("", "赤い自転車です。", "自転車")


@pytest.mark.parametrize("title", ["Summer festival", "夏祭り (summer festival)", " "])
def test_title_in_another_language_is_replaced(conn, settings, photo, title):
    assert _read(conn, settings, photo, title=title)[2] == "なつまつり"


@pytest.mark.parametrize(
    ("lines", "text", "name"),
    [
        (["Summer festival", "なつまつり", "8/3"], "なつまつり\n8/3", "なつまつり"),
        (["SUMMER FESTIVAL 2026"], "", "写真"),
        (["祭り Summer festival"], "祭り Summer festival", "写真"),
    ],
)
def test_lines_and_name_in_another_language(conn, settings, photo, lines, text, name):
    result = _read(conn, settings, photo, title="Summer festival", lines=lines)
    assert (result[0], result[2]) == (text, name)


def test_description_in_another_language_is_left_out(conn, settings, photo):
    assert _read(conn, settings, photo, content="A summer festival.")[1] == ""


def test_long_text_is_cut(conn, settings, photo):
    assert len(_read(conn, settings, photo, lines=["あ" * 1500] * 2)[0]) == MAX_TEXT_LENGTH


def test_name_of_the_user_is_kept(conn, settings, photo):
    sessions.rename_session(conn, photo, "Mine")
    assert _read(conn, settings, photo)[2] == "Mine"


def test_unusable_answer_leaves_the_photo_unread(conn, settings, photo):
    llm = FakeLLMClient({PhotoReading: lambda: photo_reading(lines=[], content="A bicycle.")})
    with raises(LLMError, "impression.not_described"):
        read_photo(conn, Assistant(llm, settings), photo)
    assert impressions.is_unread(conn, photo)


def test_note_changed_during_the_request(conn, settings, photo):
    def change_note():
        assert not conn.in_transaction
        impression = impressions.get_impression(conn, photo)
        assert impression
        change(conn, photo, impression, None, "new note")
        return photo_reading()

    assert read_photo(conn, Assistant(FakeLLMClient({PhotoReading: change_note}), settings), photo)
    changed = impressions.get_impression(conn, photo)
    assert changed and (changed["note"], changed["text"]) == ("new note", "なつまつり\n8月3日")


def test_photo_deleted_during_the_request(conn, settings, photo):
    def delete():
        sessions.delete_session(conn, photo)
        return photo_reading()

    assert not read_photo(conn, Assistant(FakeLLMClient({PhotoReading: delete}), settings), photo)


def test_two_photos_are_read_before_a_report(conn, settings, photo):
    others = [add_photo(conn, ImageData(PNG, "image/png"), "") for _ in range(2)]
    add_text(conn, "お先に", "text", "")
    llm = FakeLLMClient()
    read_before_focus(conn, Assistant(llm, settings))
    assert len(llm.calls) == 2
    assert not conn.in_transaction
    assert impressions.unread_photos(conn, 10) == [photo]
    assert not any(impressions.is_unread(conn, other) for other in others)


def test_failure_before_a_report_is_no_error(conn, settings, photo):
    read_before_focus(conn, Assistant(FakeLLMClient(fail={"PhotoReading"}), settings))
    assert impressions.is_unread(conn, photo)


def test_exhausted_quota_stops_the_reading(conn, settings, photo):
    add_photo(conn, ImageData(PNG, "image/png"), "")

    def fail():
        raise QuotaError(Text("model.no_quota", provider="Example"))

    llm = FakeLLMClient({PhotoReading: fail})
    read_before_focus(conn, Assistant(llm, settings))
    assert len(llm.calls) == 1
    assert not READING_LOCK.locked()


def test_report_does_not_wait_for_another_photo(conn, settings, photo):
    llm = FakeLLMClient()
    with READING_LOCK:
        read_before_focus(conn, Assistant(llm, settings))
    assert llm.calls == []


@pytest.mark.level("N5")
def test_description_in_the_language_of_the_interface(conn, settings, photo):
    assert _read(conn, settings, photo, content="A summer festival.")[1] == "A summer festival."
