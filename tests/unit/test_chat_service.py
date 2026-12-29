import base64
import json
from dataclasses import replace

import pytest

from jl_teacher.images import validate_image
from jl_teacher.kana import is_japanese_text, is_only_japanese
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import JAPANESE, LanguagePolicy, interface_language
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.repository import lookups, messages, renders, sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.chat import OMITTED_IMAGE_LABEL, RENDER_IMAGE_LABEL, stream_reply
from jl_teacher.services.correction import set_session_correction
from jl_teacher.services.questions import LANGUAGE_CHECK_CHARS, QUESTIONS, check_all, check_start
from tests.errors import raises
from tests.fakes import JAPANESE_ANSWER, JPEG, LEARNER_TEXT, LOOKUP_RESULT, PNG, FakeLLMClient


def _request(conn, settings, session_id, kind=Kind.KANJI):
    """The messages that are sent for the last question."""
    llm = FakeLLMClient(stream_text=JAPANESE_ANSWER)
    assert "".join(stream_reply(conn, Assistant(llm, settings), session_id, kind)) == JAPANESE_ANSWER
    ((_, request),) = llm.calls
    return request


def _session_with_render(conn):
    session_id = sessions.create_session(conn, Kind.KANJI)
    image_id = renders.add_image(conn, session_id, validate_image(PNG, 10_000))
    renders.set_render(conn, session_id, image_id, {"status": "kanji", "title": "駅"})
    return session_id


def test_kanji_messages_includes_recognition_and_render_image(conn, settings):
    session_id = _session_with_render(conn)
    attachment = renders.add_image(conn, session_id, validate_image(JPEG, 10_000))
    messages.add_message(conn, session_id, "user", "What is this?", [attachment])

    result = _request(conn, settings, session_id)
    assert result[0]["role"] == "system"
    assert json.dumps({"status": "kanji", "title": "駅"}, ensure_ascii=False) in result[0]["content"]
    parts = result[1]["content"]
    assert parts[0] == {"type": "text", "text": RENDER_IMAGE_LABEL}
    assert parts[1]["image_url"]["url"].startswith("data:image/png")
    assert parts[2] == {"type": "text", "text": "What is this?"}
    assert parts[3]["image_url"]["url"].startswith("data:image/jpeg")


def test_lookup_messages(conn, settings):
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    with pytest.raises(ValueError, match="no content"):
        _request(conn, settings, session_id, Kind.DICTIONARY)
    lookups.add_lookup(conn, session_id, "a bar", LOOKUP_RESULT)
    messages.add_message(conn, session_id, "user", "違いは？")
    system, question = _request(conn, settings, session_id, Kind.DICTIONARY)
    assert all(text in system["content"] for text in ("a bar", "居酒屋", "酒を飲ませる店。"))
    assert "wiktionary" not in system["content"]
    assert question == {"role": "user", "content": "違いは？"}


def test_kanji_messages_without_render(conn, settings):
    session_id = sessions.create_session(conn, Kind.KANJI)
    messages.add_message(conn, session_id, "user", "Hello")
    result = _request(conn, settings, session_id)
    assert "No image has been uploaded" in result[0]["content"]
    assert result[1] == {"role": "user", "content": [{"type": "text", "text": "Hello"}]}


@pytest.fixture
def ask(conn):
    """Stores a question with one image per given size."""

    def store(session_id: int, text: str, *sizes: int) -> None:
        images = [validate_image(JPEG.ljust(size, b"\x00"), 10_000) for size in sizes]
        image_ids = [renders.add_image(conn, session_id, image) for image in images]
        messages.add_message(conn, session_id, "user", text, image_ids)

    return store


def _sent(conn, settings, session_id):
    """The user messages of the request: texts and the size of each image."""

    def value(part):
        if part["type"] == "text":
            return part["text"]
        return len(base64.b64decode(part["image_url"]["url"].partition(",")[2]))

    context = _request(conn, settings, session_id)
    return [[value(part) for part in message["content"]] for message in context if message["role"] == "user"]


@pytest.fixture
def limit_images(monkeypatch):
    return lambda size: monkeypatch.setitem(PROVIDERS, "gemini", replace(PROVIDERS["gemini"], max_image_bytes=size))


def test_oldest_images_are_omitted_above_the_limit(conn, settings, ask, limit_images):
    session_id = _session_with_render(conn)
    ask(session_id, "q0", 50)
    ask(session_id, "q1", 300, 301)
    ask(session_id, "q2", 200)
    ask(session_id, "q3", 100)
    analysed = [RENDER_IMAGE_LABEL, len(PNG)]
    limit_images(len(PNG) + 600)
    # the smaller image of q0 would fit, but is older than an omitted one
    assert _sent(conn, settings, session_id) == [
        [*analysed, "q0", OMITTED_IMAGE_LABEL],
        ["q1", 300, OMITTED_IMAGE_LABEL],
        ["q2", 200],
        ["q3", 100],
    ]
    limit_images(len(PNG) + 599)
    assert _sent(conn, settings, session_id)[1] == ["q1", OMITTED_IMAGE_LABEL, OMITTED_IMAGE_LABEL]


def test_analysed_image_and_images_of_the_question_are_always_sent(conn, settings, ask, limit_images):
    limit_images(10)
    session_id = _session_with_render(conn)
    ask(session_id, "q0", 50)
    ask(session_id, "q1", 300, 301)
    assert _sent(conn, settings, session_id) == [
        [RENDER_IMAGE_LABEL, len(PNG), "q0", OMITTED_IMAGE_LABEL],
        ["q1", 300, 301],
    ]


def test_images_are_limited_without_an_analysed_image(conn, settings, ask, limit_images):
    limit_images(400)
    session_id = sessions.create_session(conn, Kind.KANJI)
    ask(session_id, "q0", 101)
    ask(session_id, "", 300)
    assert _sent(conn, settings, session_id) == [["q0", OMITTED_IMAGE_LABEL], [300]]


def test_history_window_starts_with_user_turn(conn, settings):
    # chat_history_limit is 4 in the test settings: the window would start with an assistant message
    session_id = _session_with_render(conn)
    for index in range(3):
        messages.add_message(conn, session_id, "user", f"q{index}")
        messages.add_message(conn, session_id, "assistant", f"a{index}")
    messages.add_message(conn, session_id, "user", "q3")

    result = _request(conn, settings, session_id)
    roles = [m["role"] for m in result]
    assert roles == ["system", "user", "assistant", "user"]
    assert result[1]["content"][0]["text"] == RENDER_IMAGE_LABEL  # render image moves with the window
    assert result[1]["content"][2]["text"] == "q2"


def test_stream_reply_streams_from_llm(conn, settings):
    session_id = _session_with_render(conn)
    messages.add_message(conn, session_id, "user", "Hi")
    llm = FakeLLMClient(stream_text=JAPANESE_ANSWER)
    assert "".join(stream_reply(conn, Assistant(llm, settings), session_id, Kind.KANJI)) == JAPANESE_ANSWER
    assert llm.kinds() == ["stream"]


def test_conversations_take_no_questions(conn, settings):
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    llm = FakeLLMClient()
    with pytest.raises(ValueError, match="takes no questions"):
        list(stream_reply(conn, Assistant(llm, settings), session_id, Kind.CONVERSATION))
    assert llm.calls == []


@pytest.fixture
def corrected_session(conn, settings) -> int:
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    assert set_session_correction(conn, Assistant(FakeLLMClient(), settings), session_id, LEARNER_TEXT)
    return session_id


def test_correction_messages_contain_text_and_edits(conn, settings, corrected_session):
    messages.add_message(conn, corrected_session, "user", "Why に?")
    system, question = _request(conn, settings, corrected_session, Kind.CORRECTION)
    context = json.loads(system["content"].split("\n")[-1])
    assert context["text"] == LEARNER_TEXT
    assert [(e["original"], e["corrected"], e["kind"]) for e in context["edits"]] == [
        ("学校", "学校に", "error"),
        ("行かないでした", "行きませんでした", "error"),
        ("持っています", "飼っています", "suggestion"),
    ]
    assert question == {"role": "user", "content": "Why に?"}


def test_correction_messages_need_a_correction(conn, settings):
    with pytest.raises(ValueError, match="no content"):
        _request(conn, settings, sessions.create_session(conn, Kind.CORRECTION), Kind.CORRECTION)


def test_question_is_answered_in_japanese_only(conn, settings, corrected_session):
    messages.add_message(conn, corrected_session, "user", "Why?")
    llm = FakeLLMClient(stream_text="Because it is a destination.")
    with raises(LLMError, "model.wrong_language"):
        list(stream_reply(conn, Assistant(llm, settings), corrected_session, Kind.CORRECTION))
    assert llm.kinds() == ["stream", "stream"]


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ([["これは", "「に」です。"]], ["これは「に」です。"]),
        ([["Sorry, ", "English."], ["日本語です。"]], ["日本語です。"]),
        (
            [["「I am going to the station」", "は「駅に行きます」という意味です。", "次です。"]],
            ["「I am going to the station」は「駅に行きます」という意味です。", "次です。"],
        ),
        ([[]], [""]),
    ],
)
def test_answer_is_held_back_until_its_start_is_japanese(answers, expected):
    remaining = iter(answers)
    assert list(check_start(lambda: iter(next(remaining)), is_japanese_text)) == expected


ENGLISH_END = "物をむだにすることです。In English it means wasteful."


@pytest.mark.parametrize(
    ("answers", "expected"),
    [([JAPANESE_ANSWER], JAPANESE_ANSWER), ([ENGLISH_END, JAPANESE_ANSWER], JAPANESE_ANSWER), ([""], "")],
)
def test_foreign_words_anywhere_in_an_answer_are_not_passed_on(answers, expected):
    remaining = iter(answers)
    assert list(check_all(lambda: iter(next(remaining)), is_only_japanese)) == [expected]


def test_second_answer_with_foreign_words_is_an_error():
    with raises(LLMError, "model.wrong_language"):
        list(check_all(lambda: iter([ENGLISH_END]), is_only_japanese))


def test_answer_is_streamed_after_the_check():
    pieces = iter(JAPANESE_ANSWER * 4)
    stream = check_start(lambda: pieces, is_japanese_text)
    assert len(next(stream)) == LANGUAGE_CHECK_CHARS
    assert next(stream) == (JAPANESE_ANSWER * 4)[LANGUAGE_CHECK_CHARS]


ENGLISH = interface_language()


def _kanji_answer(text, explanation):
    return list(QUESTIONS[Kind.KANJI].deliver(lambda: iter([text]), LanguagePolicy(explanation=explanation)))


@pytest.mark.parametrize("answer", ["駅", "「駅」", "入口、出口", "12画", "8"])
def test_short_answers_about_kanji(answer):
    assert _kanji_answer(answer, JAPANESE) == [answer]


@pytest.mark.parametrize("answer", ["Station", "Twelve strokes, the first one is horizontal."])
def test_answers_about_kanji_have_the_language_for_the_level(answer):
    assert _kanji_answer(answer, ENGLISH) == [answer]
    with raises(LLMError, "model.wrong_language"):
        _kanji_answer(answer, JAPANESE)
