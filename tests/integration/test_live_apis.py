"""Smoke tests against the real Gemini and Jotoba APIs. Run: RUN_LIVE_TESTS=1 uv run pytest -m live --no-cov"""

import os

import pytest

from jl_teacher.config import load_settings
from jl_teacher.dictionary.client import JotobaClient
from jl_teacher.images import validate_image
from jl_teacher.kana import is_japanese_text
from jl_teacher.llm.client import GeminiClient
from jl_teacher.repository import messages, sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.chat import stream_reply
from jl_teacher.services.correction import NO_ERRORS, NotJapaneseError, correct_text, set_session_correction
from jl_teacher.services.recognition import recognize_image
from tests.conftest import FIXTURES

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("RUN_LIVE_TESTS") != "1", reason="set RUN_LIVE_TESTS=1 to call Gemini"),
]


@pytest.fixture
def live():
    settings = load_settings()
    return settings, GeminiClient(settings), JotobaClient(settings)


def test_kanji_image_is_rendered(live):
    settings, llm, dictionary = live
    image = validate_image((FIXTURES / "kanji.png").read_bytes(), settings.max_upload_bytes)
    result = recognize_image(llm, dictionary, settings, image)
    assert result["status"] == "kanji"
    text = "".join(segment["text"] for line in result["lines"] for segment in line)
    assert "東京" in text
    assert {"東", "京", "駅"} <= set(result["kanji"])
    assert result["kanji"]["駅"] == {
        "meanings": ["station"],
        "onyomi": ["エキ"],
        "kunyomi": [],
        "nanori": [],
        "source": "dictionary",
    }


@pytest.mark.parametrize(
    ("fixture", "expected_lines"),
    [
        # vertical columns (top to bottom, right column first) must come out as left-to-right lines
        ("vertical.png", ["東京駅で", "コーヒーを", "飲みました。"]),
        # horizontal heading above vertical columns
        ("mixed.png", ["日本語の勉強", "毎日練習する", "漢字を覚える"]),
    ],
)
def test_vertical_text_is_transcribed_in_reading_order(live, fixture, expected_lines):
    settings, llm, dictionary = live
    image = validate_image((FIXTURES / fixture).read_bytes(), settings.max_upload_bytes)
    result = recognize_image(llm, dictionary, settings, image)
    assert result["status"] == "kanji"
    # compare the text per line; the split into words may differ between runs
    assert ["".join(segment["text"] for segment in line) for line in result["lines"]] == expected_lines


def test_latin_image_has_no_kanji(live):
    settings, llm, dictionary = live
    image = validate_image((FIXTURES / "latin.png").read_bytes(), settings.max_upload_bytes)
    assert recognize_image(llm, dictionary, settings, image)["message"] == "No Kanji found."


def test_jotoba_batches_more_than_ten_kanji(live):
    _, _, dictionary = live
    chars = list("一二三四五六七八九十百千万")
    entries = dictionary.lookup(chars)
    assert list(entries) == chars
    assert all(entry.onyomi and entry.meanings for entry in entries.values())


def test_wrong_text_is_corrected(live):
    settings, llm, _ = live
    result = correct_text(llm, settings, "昨日は学校に行かないでした。")
    changed = [s["before"] + s["added"] + s["after"] for s in result["segments"] if s["kind"] == "error"]
    assert len(changed) == 1
    assert changed[0].startswith(("行きませんでした", "行かなかった"))
    assert is_japanese_text(result["summary"])


def test_correct_text_has_no_errors(live):
    settings, llm, _ = live
    result = correct_text(llm, settings, "明日は休みなので、家でゆっくりするつもりです。")
    assert result["summary"] == NO_ERRORS


def test_chinese_text_is_not_japanese(live):
    settings, llm, _ = live
    with pytest.raises(NotJapaneseError):
        correct_text(llm, settings, "今天天气很好，我们去公园吧。")


def test_english_question_is_answered_in_japanese(live, conn):
    settings, llm, _ = live
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, llm, settings, session_id, "学校行く時、バス乗ります。")
    messages.add_message(conn, session_id, "user", "Why do I need に here? Please explain it in English.")
    assert is_japanese_text("".join(stream_reply(conn, llm, settings, session_id, Kind.CORRECTION)))
