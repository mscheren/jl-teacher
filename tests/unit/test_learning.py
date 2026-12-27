"""Learning focus: facts of the sessions, request, checks of the answer and the summary without the model."""

import json
from dataclasses import replace

import pytest

from jl_teacher.images import ImageData
from jl_teacher.llm.schemas.learning import LearningFocus
from jl_teacher.repository import conversations, lookups, messages, renders, sessions
from jl_teacher.repository.focus import get_report, latest_report
from jl_teacher.repository.learning import recent_facts
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.correction import set_session_correction
from jl_teacher.services.learning import MAX_LENGTH, MAX_SESSION_LENGTH, UNUSABLE, create_focus
from jl_teacher.settings_store import FocusSettings
from tests.fakes import LEARNER_TEXT, LOOKUP_RESULT, PNG, UNAVAILABLE, FakeLLMClient, learning_focus

ALWAYS = "2000-01-01 00:00:00"


def _correction(conn, settings) -> int:
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, FakeLLMClient(), settings, session_id, LEARNER_TEXT)
    return session_id


def _conversation(conn, *texts) -> int:
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    conversations.set_situation(conn, session_id, "ラーメン屋で食事する", "客", "店員")
    for text in texts:
        messages.add_message(conn, session_id, "user", text)
        messages.add_message(conn, session_id, "assistant", "はい。")
    return session_id


def _kanji(conn, *lines, question=None) -> int:
    session_id = sessions.create_session(conn, Kind.KANJI)
    image_id = renders.add_image(conn, session_id, ImageData(PNG, "image/png"))
    words: list[list[renders.Word]] = [[{"text": char, "reading": ""} for char in line] for line in lines]
    result: renders.KanjiResult = {"status": "kanji", "title": lines[0], "lines": words, "kanji": {}}
    renders.set_render(conn, session_id, image_id, result)
    if question:
        messages.add_message(conn, session_id, "user", question)
        messages.add_message(conn, session_id, "assistant", "Answer")
    return session_id


def test_facts_of_a_dictionary_session(conn):
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    assert _facts(conn) == []
    lookups.add_lookup(conn, session_id, "a bar", LOOKUP_RESULT)
    messages.add_message(conn, session_id, "user", "酒場と違いますか。")
    [facts] = _facts(conn)
    assert facts["texts"] == ["居酒屋（いざかや）: 酒を飲ませる店。 第二の意味。"]
    assert facts["questions"] == ["酒場と違いますか。"]
    assert "a bar" not in str(facts)


def _changed(conn, session_id, time):
    conn.execute("UPDATE sessions SET updated_at = datetime('now', ?) WHERE id = ?", (time, session_id))


def _facts(conn, kinds=tuple(Kind)):
    return list(recent_facts(conn, ALWAYS, kinds))


@pytest.fixture
def create(conn, settings):
    def run(llm=None, **options):
        return create_focus(conn, llm or FakeLLMClient(), replace(settings, focus=FocusSettings(**options)))

    return run


def _sent(llm) -> list[dict]:
    """The sessions in the last request."""
    return json.loads(llm.calls[-1][1][1]["content"])


def test_facts_of_a_correction(conn, settings):
    session_id = _correction(conn, settings)
    messages.add_message(conn, session_id, "user", "なぜですか。")
    messages.add_message(conn, session_id, "assistant", "移動だからです。")
    [facts] = _facts(conn)
    assert (facts["session"], facts["function"], facts["texts"]) == (session_id, "correction", [])
    assert facts["mistakes"][1] == {
        "original": "行かないでした",
        "corrected": "行きませんでした",
        "kind": "error",
        "explanation": "過去の否定の形です。",
    }
    assert [mistake["kind"] for mistake in facts["mistakes"]] == ["error", "error", "suggestion"]
    assert facts["context"] == "助詞と動詞の形を直しました。"
    assert facts["questions"] == ["なぜですか。"]


def test_facts_of_a_conversation(conn):
    _conversation(conn, "ラーメンをください。", "水もください。")
    [facts] = _facts(conn)
    assert (facts["context"], facts["texts"]) == ("ラーメン屋で食事する", ["ラーメンをください。", "水もください。"])
    assert (facts["mistakes"], facts["questions"]) == ([], [])


def test_facts_of_an_image(conn):
    _kanji(conn, "東京駅", "出口", question="What does 出口 mean?")
    [facts] = _facts(conn)
    assert (facts["texts"], facts["questions"]) == (["東京駅", "出口"], ["What does 出口 mean?"])


def test_empty_sessions_are_left_out(conn):
    for kind in Kind:
        sessions.create_session(conn, kind)
    session_id = sessions.create_session(conn, Kind.KANJI)
    image_id = renders.add_image(conn, session_id, ImageData(PNG, "image/png"))
    renders.set_render(conn, session_id, image_id, {"status": "no_kanji", "message": "No Kanji found.", "title": "Cat"})
    assert _facts(conn) == []


def test_selection_of_sessions(conn, create):
    old, first, second = (_conversation(conn, text) for text in ("古い", "一", "二"))
    _changed(conn, old, "-8 days")
    _changed(conn, first, "-6 days")
    image = _kanji(conn, "駅")
    _changed(conn, image, "-1 hour")
    llm = FakeLLMClient()
    create(llm)
    assert [session["session"] for session in _sent(llm)] == [second, image, first]
    create(llm, days=30, kinds=(Kind.CONVERSATION,))
    assert [session["session"] for session in _sent(llm)] == [second, first, old]
    create(llm, max_sessions=1)
    assert [session["session"] for session in _sent(llm)] == [second]


def test_request_is_limited(conn, create):
    _conversation(conn, *(f"{number}番" + "あ" * 1000 for number in range(40)))
    for _ in range(10):
        _conversation(conn, *("い" * 300 for _ in range(12)))
    llm = FakeLLMClient()
    create(llm)
    assert MAX_LENGTH - MAX_SESSION_LENGTH < len(llm.calls[0][1][1]["content"]) <= MAX_LENGTH
    create(llm, max_sessions=11, days=1, kinds=(Kind.CONVERSATION,), goal="x")
    assert len(_sent(llm)) < 11


def test_oldest_texts_of_a_long_session_are_left_out(conn, create):
    _conversation(conn, *(f"{number}番" + "あ" * 1000 for number in range(40)))
    llm = FakeLLMClient()
    create(llm)
    [session] = _sent(llm)
    assert session["texts"][-1].startswith("39番")
    assert session["texts"][-1].endswith("…")
    assert not any(text.startswith("0番") for text in session["texts"])


def test_report_of_the_model(conn, create):
    session_id = _conversation(conn, "学校行く。")
    answer = learning_focus(session_id, 999, session_id)
    llm = FakeLLMClient({LearningFocus: lambda: answer})
    report = create(llm)
    assert (report["source"], report["title"]) == ("model", "Particles and past forms")
    assert report["notification"] == "Practise に for destinations and the negative past today."
    assert [point["sessions"] for point in report["result"]["points"]] == [[session_id], []]
    assert report["result"]["problem"] == ""
    assert get_report(conn, report["id"]) == latest_report(conn) == report


def test_options_are_part_of_the_prompt(conn, create):
    _conversation(conn, "はい。")
    llm = FakeLLMClient()
    create(llm, points=1, language="German", goal="JLPT N4")
    system = llm.calls[0][1][0]["content"]
    assert "Choose one point," in system
    assert "in German." in system
    assert system.endswith("JLPT N4")
    assert len(create(llm, points=1)["result"]["points"]) == 1


def test_same_content_is_not_requested_twice(conn, create):
    session_id = _conversation(conn, "はい。")
    llm = FakeLLMClient()
    first = create(llm)
    sessions.rename_session(conn, session_id, "Mine")
    assert create(llm) == first
    assert len(llm.calls) == 1
    messages.add_message(conn, session_id, "user", "いいえ。")
    assert create(llm)["id"] != first["id"]
    assert len(llm.calls) == 2


def test_nothing_is_requested_without_sessions(create):
    llm = FakeLLMClient()
    assert create(llm) is None
    assert not llm.calls


def test_summary_without_the_model(conn, create, settings):
    first, second = _correction(conn, settings), _correction(conn, settings)
    chat = _conversation(conn, "はい。")
    sessions.rename_session(conn, chat, "At the restaurant")
    report = create(FakeLLMClient(fail={"LearningFocus"}), points=4)
    assert (report["source"], report["title"]) == ("local", "3 sessions in the last 7 days")
    assert report["result"]["problem"] == UNAVAILABLE
    points = report["result"]["points"]
    assert [point["topic"] for point in points][-1] == "At the restaurant"
    assert points[1]["topic"] == "行かないでした → 行きませんでした"
    assert points[1]["reason"] == "過去の否定の形です。"
    assert sorted(points[1]["sessions"]) == [first, second]
    assert report["notification"].startswith("Review: 学校 → 学校に, 行かないでした → 行きませんでした")


def test_summary_without_the_model_is_replaced_later(conn, create):
    _conversation(conn, "はい。")
    failing = FakeLLMClient(fail={"LearningFocus"})
    local = create(failing)
    assert create(failing)["id"] == local["id"]
    report = create()
    assert (report["id"], report["source"]) == (local["id"], "model")
    assert conn.execute("SELECT COUNT(*) FROM focus_reports").fetchone()[0] == 1


@pytest.mark.parametrize("field", ["topic", "reason"])
def test_unusable_answer_gives_a_summary(conn, create, field):
    _conversation(conn, "はい。")
    answer = learning_focus()
    for point in answer.points:
        setattr(point, field, " ")
    llm = FakeLLMClient({LearningFocus: lambda: answer})
    report = create(llm)
    assert (report["source"], report["result"]["problem"]) == ("local", UNUSABLE)
    assert len(llm.calls) == 1


def test_missing_title_and_long_notification(conn, create):
    _conversation(conn, "はい。")
    answer = learning_focus().model_copy(update={"title": " ", "notification": "a " * 300})
    report = create(FakeLLMClient({LearningFocus: lambda: answer}))
    assert report["title"] == "Particle に, Negative past"
    assert len(report["notification"]) == 200
    answer.notification = ""
    assert create(FakeLLMClient({LearningFocus: lambda: answer}), days=8) == report
    report = create(FakeLLMClient({LearningFocus: lambda: answer}), points=2)
    assert report["notification"] == "Particle に, Negative past"
