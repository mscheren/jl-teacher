import pytest

from jl_teacher.llm.assistant import Assistant
from jl_teacher.repository import sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.titles import (
    TEXT_TITLE_LENGTH,
    apply_title,
    clean_title,
    infer_title_from_message,
    text_title,
)
from tests.fakes import FakeLLMClient


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('  "Tokyo   Station sign". ', "Tokyo Station sign"),
        ("「駅の看板」", "駅の看板"),
        ("x" * 100, "x" * sessions.MAX_NAME_LENGTH),
        ('" . "', None),
    ],
)
def test_clean_title(raw, expected):
    assert clean_title(raw) == expected


def test_apply_title_only_replaces_placeholder(conn):
    session_id = sessions.create_session(conn, Kind.KANJI)
    assert apply_title(conn, session_id, "First")
    assert not apply_title(conn, session_id, "Second")
    assert sessions.get_session(conn, session_id)["name"] == "First"


def test_apply_title_never_overwrites_user_name(conn):
    session_id = sessions.create_session(conn, Kind.KANJI)
    sessions.rename_session(conn, session_id, "Mine")
    assert not apply_title(conn, session_id, "Inferred")
    assert sessions.get_session(conn, session_id)["name_source"] == "user"


def test_infer_title_from_message(conn, settings):
    llm = FakeLLMClient()
    session_id = sessions.create_session(conn, Kind.KANJI)
    assert infer_title_from_message(conn, Assistant(llm, settings), session_id, "What does 駅 mean?")
    assert sessions.get_session(conn, session_id)["name"] == "Kanji questions"
    # second message: name already set, no further LLM call
    assert not infer_title_from_message(conn, Assistant(llm, settings), session_id, "And 東?")
    assert llm.kinds() == ["parse:SessionTitle"]


def test_infer_title_skips_empty_message(conn, settings):
    llm = FakeLLMClient()
    session_id = sessions.create_session(conn, Kind.KANJI)
    assert not infer_title_from_message(conn, Assistant(llm, settings), session_id, "  ")
    assert llm.calls == []


def test_infer_title_failure_keeps_placeholder(conn, settings):
    llm = FakeLLMClient(fail={"SessionTitle"})
    session_id = sessions.create_session(conn, Kind.KANJI)
    assert not infer_title_from_message(conn, Assistant(llm, settings), session_id, "Hello")
    assert sessions.get_session(conn, session_id)["name"] == sessions.DEFAULT_NAMES[Kind.KANJI]


def _lines(*texts):
    return [[{"text": text, "reading": ""}] for text in texts]


def test_text_title_uses_transcribed_text():
    assert text_title(_lines("往人")) == "往人"
    assert text_title(_lines("日本語の勉強", "毎日練習する")) == "日本語の勉強 毎日練習する"


def test_text_title_cuts_long_text():
    title = text_title(_lines("漢" * 40))
    assert title == "漢" * TEXT_TITLE_LENGTH + "…"
