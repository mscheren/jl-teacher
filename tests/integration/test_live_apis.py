"""Smoke tests against Gemini, Jotoba and Edge TTS. Run: RUN_LIVE_TESTS=1 uv run pytest -m live --no-cov"""

import asyncio
import json
import os
import struct
import zlib

import edge_tts
import pytest

from jl_teacher.audio import Recording
from jl_teacher.config import load_settings
from jl_teacher.dictionary.client import JotobaClient
from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.dictionary.words import WordEntry
from jl_teacher.images import ImageData, validate_image
from jl_teacher.kana import is_japanese_text
from jl_teacher.llm import transport
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.capabilities import CapabilityMemory
from jl_teacher.llm.client import OpenAICompatibleClient, llm_endpoint
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.repository import conversations, impressions, messages, renders, sessions
from jl_teacher.repository.messages import NOT_UNDERSTOOD
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.chat import OMITTED_IMAGE_LABEL, stream_reply
from jl_teacher.services.connection_test import ConnectionTest
from jl_teacher.services.conversation import take_turn
from jl_teacher.services.correction import NotJapaneseError, correct_text, set_session_correction
from jl_teacher.services.impressions import add_photo
from jl_teacher.services.lookup import Dictionaries, look_up
from jl_teacher.services.photo_reading import read_photo
from jl_teacher.services.recognition import recognize_image
from jl_teacher.speech.synthesis import AUDIO_MIME, VOICES, EdgeSynthesizer
from jl_teacher.speech.transcription import GeminiTranscriber
from tests.conftest import FIXTURES
from tests.fakes import FakeLLMClient, silence

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("RUN_LIVE_TESTS") != "1", reason="set RUN_LIVE_TESTS=1 to call the real services"
    ),
]


@pytest.fixture
def live():
    settings = load_settings()
    return settings, OpenAICompatibleClient(llm_endpoint(settings)), JotobaClient(settings)


def test_connection_test_finds_no_problems(live):
    settings, _, _ = live
    memory = CapabilityMemory()
    client = OpenAICompatibleClient(llm_endpoint(settings), memory=memory)
    checks = ConnectionTest(client, GeminiTranscriber(settings), memory, settings).run()
    assert [(check["status"], check["messages"]) for check in checks] == [("ok", ())] * 6


def test_words_in_the_dictionary(live):
    _, _, dictionary = live
    word = dictionary.find_word("木洩れ日", "こもれび")
    assert word == WordEntry("木漏れ日", "こもれび", ["名詞"])
    assert dictionary.find_word("傘を差す", "かさをさす") is None


def test_kanji_image_is_rendered(live):
    settings, llm, dictionary = live
    image = validate_image((FIXTURES / "kanji.png").read_bytes(), settings.max_upload_bytes)
    result = recognize_image(Assistant(llm, settings), dictionary, image)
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
    result = recognize_image(Assistant(llm, settings), dictionary, image)
    assert result["status"] == "kanji"
    # compare the text per line; the split into words may differ between runs
    assert ["".join(segment["text"] for segment in line) for line in result["lines"]] == expected_lines


def test_latin_image_has_no_kanji(live):
    settings, llm, dictionary = live
    image = validate_image((FIXTURES / "latin.png").read_bytes(), settings.max_upload_bytes)
    assert recognize_image(Assistant(llm, settings), dictionary, image)["status"] == "no_kanji"


def test_jotoba_batches_more_than_ten_kanji(live):
    _, _, dictionary = live
    chars = list("一二三四五六七八九十百千万")
    entries = dictionary.lookup(chars)
    assert list(entries) == chars
    assert all(entry.onyomi and entry.meanings for entry in entries.values())


def test_wrong_text_is_corrected(live):
    settings, llm, _ = live
    result = correct_text(Assistant(llm, settings), "昨日は学校に行かないでした。")
    changed = [s["before"] + s["added"] + s["after"] for s in result["segments"] if s["kind"] == "error"]
    assert len(changed) == 1
    assert changed[0].startswith(("行きませんでした", "行かなかった"))
    assert is_japanese_text(result["summary"])


def test_correct_text_has_no_errors(live):
    settings, llm, _ = live
    result = correct_text(Assistant(llm, settings), "明日は休みなので、家でゆっくりするつもりです。")
    assert result["summary"] == ""


def test_chinese_text_is_not_japanese(live):
    settings, llm, _ = live
    with pytest.raises(NotJapaneseError):
        correct_text(Assistant(llm, settings), "今天天气很好，我们去公园吧。")


def test_english_question_is_answered_in_japanese(live, conn):
    settings, llm, _ = live
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, Assistant(llm, settings), session_id, "学校行く時、バス乗ります。")
    messages.add_message(conn, session_id, "user", "Why do I need に here? Please explain it in English.")
    assert is_japanese_text("".join(stream_reply(conn, Assistant(llm, settings), session_id, Kind.CORRECTION)))


def _noise(width: int, height: int) -> ImageData:
    """A PNG of random pixels, which cannot be compressed (3 bytes per pixel)."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + os.urandom(width * 3) for _ in range(height))
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return validate_image(data, 10_000_000)


def test_question_with_the_largest_images_is_answered(live, conn, monkeypatch):
    monkeypatch.setattr(transport, "MAX_RETRIES", 0)  # every attempt uploads almost 20 MB
    settings, llm, _ = live
    session_id = sessions.create_session(conn, Kind.KANJI)
    analysed = renders.add_image(conn, session_id, validate_image((FIXTURES / "kanji.png").read_bytes(), 10_000_000))
    renders.set_render(conn, session_id, analysed, {"status": "no_kanji", "title": ""})
    noise = [renders.add_image(conn, session_id, _noise(1240, 1236)) for _ in range(4)]
    messages.add_message(conn, session_id, "user", "These images show noise.", noise)
    messages.add_message(conn, session_id, "assistant", "OK.")
    messages.add_message(conn, session_id, "user", "Which train station is named in the analysed image?")
    recorder = FakeLLMClient()
    list(stream_reply(conn, Assistant(recorder, settings), session_id, Kind.KANJI))
    request = json.dumps(recorder.calls[0][1])
    assert request.count(OMITTED_IMAGE_LABEL) == 1
    assert PROVIDERS["gemini"].max_image_bytes * 4 / 3 * 0.97 < len(request) < 20_000_000
    answer = "".join(stream_reply(conn, Assistant(llm, settings), session_id, Kind.KANJI))
    assert "東京" in answer or "Tokyo" in answer


def test_described_word_is_found(live):
    settings, llm, dictionary = live
    dictionaries = Dictionaries(dictionary, DefinitionDictionary())
    entry = look_up(Assistant(llm, settings), dictionaries, "sunlight that shines through the leaves of trees")[
        "entries"
    ][0]
    assert (entry["term"], entry["reading"]) == ("木漏れ日", "こもれび")
    assert (entry["check"], entry["source"]) == ("found", "wiktionary")
    assert is_japanese_text(entry["example"])


def test_photo_of_an_impression_is_read(live, conn):
    settings, llm, _ = live
    session_id = add_photo(conn, validate_image((FIXTURES / "poster.png").read_bytes(), 10_000_000), "")
    assert read_photo(conn, Assistant(llm, settings), session_id)
    impression, render = impressions.get_impression(conn, session_id), renders.get_render(conn, session_id)
    assert impression and "なつまつり" in impression["text"]
    assert render and is_japanese_text(render["result"]["content"])


def test_partner_takes_the_role_and_keeps_it(live, conn):
    settings, llm, _ = live
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    for text in ("いらっしゃいませ。何名様ですか。", "こちらの席へどうぞ。お飲み物は何にしますか。"):
        take_turn(conn, Assistant(llm, settings), session_id, text)
        situation = conversations.get_situation(conn, session_id)
        assert "客" in situation["partner_role"]
    replies = [message["content"] for message in messages.list_messages(conn, session_id) if message["role"] != "user"]
    assert all(is_japanese_text(reply) and reply != NOT_UNDERSTOOD for reply in replies)


def test_voices_are_those_of_edge_tts():
    offered = asyncio.run(edge_tts.list_voices())
    japanese = {(voice["ShortName"], voice["Gender"].lower()) for voice in offered if voice["Locale"] == "ja-JP"}
    assert japanese == {(voice.id, voice.gender) for voice in VOICES}


@pytest.mark.parametrize("voice", VOICES, ids=lambda voice: voice.name)
def test_text_is_spoken(voice):
    audio = EdgeSynthesizer().synthesize("はい、少々お待ちください。", voice.id)
    assert audio.startswith((b"\xff\xf3", b"ID3"))
    assert len(audio) > 5000


@pytest.mark.parametrize(
    ("voice", "text", "expected"),
    [
        (VOICES[1].id, "すみません、ビールを二本ください。", ("ビールを2本", "ビールを二本")),
        ("en-US-AriaNeural", "Where is the station?", ("Where is the station?",)),
    ],
)
def test_speech_is_recognized(live, voice, text, expected):
    settings, _, _ = live
    recording = Recording(data=EdgeSynthesizer().synthesize(text, voice), mime=AUDIO_MIME)
    heard = GeminiTranscriber(settings).transcribe(recording)
    assert any(part in heard for part in expected), heard


def test_silence_is_recognized_as_empty_text(live):
    settings, _, _ = live
    assert GeminiTranscriber(settings).transcribe(Recording(data=silence(2), mime="audio/wav")) == ""
