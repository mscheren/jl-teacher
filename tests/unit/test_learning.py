"""Learning focus: facts of the sessions, request, checks of the answer and the summary without the model."""

import json
from dataclasses import replace
from typing import Any, cast

import pytest

from jl_teacher.catalogue import catalogue
from jl_teacher.images import ImageData
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.schemas.focus import (
    LearningFocus,
    LearningPoint,
    SolvedFocus,
    SolvedPoint,
    SolvedWord,
    WordToReview,
)
from jl_teacher.repository import conversations, corrections, lookups, messages, renders, sessions, summaries
from jl_teacher.repository.focus import get_report, latest_report
from jl_teacher.repository.learning import recent_facts
from jl_teacher.repository.lookups import LookupEntry
from jl_teacher.repository.messages import NOT_UNDERSTOOD, AskedHelp
from jl_teacher.repository.sessions import FUNCTIONS, Kind
from jl_teacher.services.correction import set_session_correction
from jl_teacher.services.focus_answer import UNUSABLE
from jl_teacher.services.focus_request import LOOKUPS, MAX_LOOKUPS, SESSIONS
from jl_teacher.services.impressions import add_text
from jl_teacher.services.learning import create_focus
from jl_teacher.services.titles import PLACEHOLDER_NAMES
from jl_teacher.settings_store import FocusSettings, LearnerSettings
from tests.fakes import (
    ASKED,
    LEARNER_TEXT,
    LOOKUP_RESULT,
    PNG,
    SUGGESTED,
    SUMMARY_RESULT,
    UNAVAILABLE,
    UNAVAILABLE_TEXT,
    FakeLLMClient,
    learning_focus,
    review_text,
    without_uids,
)

ALWAYS = "2000-01-01 00:00:00"


def _correction(conn, settings) -> int:
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, Assistant(FakeLLMClient(), settings), session_id, LEARNER_TEXT)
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
    assert facts["word"] == {
        "term": "居酒屋",
        "reading": "いざかや",
        "definitions": "酒を飲ませる店。 第二の意味。",
        "explanation": "",
        "example": "友達と居酒屋で飲みました。",
    }
    assert facts["questions"] == ["酒場と違いますか。"]
    assert "a bar" not in str(facts)


def _lookup(conn, *questions) -> int:
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    lookups.add_lookup(conn, session_id, "a bar", LOOKUP_RESULT)
    for question in questions:
        messages.add_message(conn, session_id, "user", question)
    return session_id


def _changed(conn, session_id, time):
    conn.execute("UPDATE sessions SET updated_at = datetime('now', ?) WHERE id = ?", (time, session_id))


def _facts(conn, kinds=FUNCTIONS):
    return list(recent_facts(conn, ALWAYS, kinds))


@pytest.fixture
def create(conn, settings):
    def run(llm=None, language="en", goal="", **options):
        learner = LearnerSettings(goal=goal)
        changed = replace(settings, language=language, learner=learner, focus=FocusSettings(**options))
        return create_focus(conn, Assistant(llm or FakeLLMClient(), changed))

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


def test_text_without_mistakes_is_practice_as_well(conn):
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    corrections.add_correction(
        conn, session_id, "はい。", {"segments": [], "summary": "", "intended_meaning": "はい。"}
    )
    assert [facts["session"] for facts in _facts(conn)] == [session_id]


def test_facts_of_a_conversation(conn):
    _conversation(conn, "ラーメンをください。", "Water, please", "水もください。")
    [facts] = _facts(conn)
    assert (facts["context"], facts["texts"]) == ("ラーメン屋で食事する", ["ラーメンをください。", "水もください。"])
    assert (facts["mistakes"], facts["questions"]) == ([], [])


def _close(conn, session_id, **values) -> None:
    last = messages.list_messages(conn, session_id)[-1]["id"]
    assert summaries.add_summary(conn, session_id, {**SUMMARY_RESULT, **values}, last)


def test_facts_of_a_closed_conversation(conn):
    session_id = _conversation(conn, "友達と駅に会う。")
    unnatural = {**SUMMARY_RESULT["corrections"][0], "category": "unnatural"}
    _close(conn, session_id, corrections=[*SUMMARY_RESULT["corrections"], unnatural])
    [facts] = _facts(conn)
    assert (facts["context"], facts["texts"]) == ("ラーメン屋で食事する", [])
    mistake = {"original": "駅に会う", "corrected": "駅で会う", "explanation": "場所は「で」です。"}
    assert facts["mistakes"] == [{**mistake, "kind": "error"}, {**mistake, "kind": "suggestion"}]
    summaries.delete_summary(conn, session_id)
    [facts] = _facts(conn)
    assert (facts["texts"], facts["mistakes"]) == (["友達と駅に会う。"], [])


def _ask(conn, session_id, text, **values) -> None:
    """The learner says something with the help of the Answer Assistant."""
    message_id = messages.add_message(conn, session_id, "user", text)
    asked = cast(AskedHelp, {**ASKED, **values})
    messages.set_help(conn, message_id, {"asked": asked})
    messages.add_message(conn, session_id, "assistant", "はい。")


@pytest.mark.parametrize(
    ("text", "chosen", "suggested", "use"),
    [
        (SUGGESTED[1], 1, SUGGESTED[1], "unchanged"),
        (f"はい、{SUGGESTED[1]}", 1, SUGGESTED[1], "unchanged"),
        (SUGGESTED[2], None, SUGGESTED[2], "unchanged"),  # spoken instead of clicked
        ("ラーメンを二つください。", 1, SUGGESTED[1], "changed"),
        ("ラーメン！", None, SUGGESTED[0], "not used"),
    ],
)
def test_what_the_learner_wanted_to_say(conn, text, chosen, suggested, use):
    session_id = _conversation(conn)
    _ask(conn, session_id, text, chosen=chosen)
    [facts] = _facts(conn)
    expected = {"wish": ASKED["wish"], "suggested": suggested, "use": use, "not_understood": ""}
    assert facts["helps"] == [expected]
    assert facts["texts"] == ([] if text in SUGGESTED else [text])
    _close(conn, session_id, corrections=[])
    assert _facts(conn)[0]["helps"] == [expected]


def test_suggested_answers_of_the_partner_are_no_texts_of_the_learner(conn):
    session_id = _conversation(conn, "こんにちは。")
    partner = messages.list_messages(conn, session_id)[-1]["id"]
    messages.set_help(conn, partner, {"replies": ["はい、お茶です。"]})
    messages.add_message(conn, session_id, "user", "はい、お茶です")
    assert _facts(conn)[0]["texts"] == ["こんにちは。"]
    answer = messages.add_message(conn, session_id, "assistant", NOT_UNDERSTOOD)
    messages.set_help(conn, answer, {"how_to_say": "水もください。"})
    messages.add_message(conn, session_id, "user", "水もください")
    assert _facts(conn)[0]["texts"] == ["こんにちは。"]
    messages.add_message(conn, session_id, "assistant", "はい。")
    messages.add_message(conn, session_id, "user", "水もください")  # later without help
    assert _facts(conn)[0]["texts"] == ["こんにちは。", "水もください"]


def test_suggestion_that_contains_another_one(conn):
    session_id = _conversation(conn)
    _ask(conn, session_id, "はい、お願いします。", suggestions=["はい。", "はい、お願いします。"], chosen=1)
    assert _facts(conn)[0]["helps"][0]["suggested"] == "はい、お願いします。"


def test_long_wishes_are_limited(conn, create):
    session_id = _conversation(conn)
    for number in range(40):
        _ask(conn, session_id, "はい。", wish=f"{number}: " + "wish " * 200)
    llm = FakeLLMClient()
    create(llm)
    assert len(llm.calls[0][1][1]["content"]) <= SESSIONS.per_session + 2  # brackets of the list
    [session] = _sent(llm)
    assert session["helps"][-1]["wish"].startswith("39: ")


def test_line_that_the_learner_did_not_understand(conn, create):
    session_id = _conversation(conn, "すみません。")
    messages.add_message(conn, session_id, "assistant", "ご注文は？")
    messages.add_message(conn, session_id, "user", "What?")
    messages.add_message(conn, session_id, "assistant", NOT_UNDERSTOOD)
    _ask(conn, session_id, "もう一度お願いします。", kind="not_understood", wish="", chosen=None)
    _ask(conn, session_id, "はい。", kind="ideas", wish="", chosen=None)
    llm = FakeLLMClient()
    create(llm)
    assert _sent(llm)[0]["helps"] == [{"not_understood": "ご注文は？"}]


def test_report_without_the_model_ignores_helps(conn, create):
    session_id = _conversation(conn)
    _ask(conn, session_id, SUGGESTED[1])
    [point] = create(FakeLLMClient(fail={"LearningFocus"}))["result"]["points"]
    assert point["topic"] == str(PLACEHOLDER_NAMES[Kind.CONVERSATION])


def test_wrapping_up_leads_to_a_new_report(conn, create):
    session_id = _conversation(conn, "友達と駅に会う。")
    first = create()
    _close(conn, session_id)
    second = create()
    assert second["id"] != first["id"]
    summaries.delete_summary(conn, session_id)
    assert create()["id"] != second["id"]


def test_report_without_the_model_for_closed_conversations(conn, create):
    session_id, other = _conversation(conn, "友達と駅に会う。"), _conversation(conn, "はい。")
    _close(conn, session_id)
    _close(conn, other, corrections=[])
    points = create(FakeLLMClient(fail={"LearningFocus"}))["result"]["points"]
    assert [(point["topic"], point["sessions"]) for point in points] == [
        ("駅に会う → 駅で会う", [session_id]),
        (str(PLACEHOLDER_NAMES[Kind.CONVERSATION]), [other]),
    ]


def test_most_useful_mistakes_of_a_long_summary_are_kept(conn, create):
    session_id = _conversation(conn, "友達と駅に会う。")
    long = {**SUMMARY_RESULT["corrections"][0], "explanation": "長" * 390}
    _close(conn, session_id, corrections=[{**long, "quote": str(number)} for number in range(15)])
    llm = FakeLLMClient()
    create(llm)
    sent = [mistake["original"] for mistake in _sent(llm)[0]["mistakes"]]
    assert 0 < len(sent) < 15
    assert sent == [str(number) for number in range(len(sent))]


def test_facts_of_an_image(conn):
    _kanji(conn, "東京駅", "出口", question="What does 出口 mean?")
    [facts] = _facts(conn)
    assert (facts["texts"], facts["questions"]) == (["東京駅", "出口"], ["What does 出口 mean?"])


def test_empty_sessions_are_left_out(conn):
    for kind in FUNCTIONS:
        sessions.create_session(conn, kind)
    session_id = sessions.create_session(conn, Kind.KANJI)
    image_id = renders.add_image(conn, session_id, ImageData(PNG, "image/png"))
    renders.set_render(conn, session_id, image_id, {"status": "no_kanji", "title": "Cat"})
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
    assert SESSIONS.characters - SESSIONS.per_session < len(llm.calls[0][1][1]["content"]) <= SESSIONS.characters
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
    create(llm, points=1, language="de", goal="JLPT N4")
    system = llm.calls[0][1][0]["content"]
    assert "Choose one point," in system
    assert "in German," in system
    assert "JLPT N4" in system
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


def test_summary_names_sessions_without_a_name(conn, create):
    _conversation(conn, "はい。")
    [point] = create(FakeLLMClient(fail={"LearningFocus"}))["result"]["points"]
    assert point["topic"] == str(PLACEHOLDER_NAMES[Kind.CONVERSATION])


@pytest.mark.parametrize(
    ("days", "has_impression", "title"),
    [
        (7, False, "2 Sitzungen in den letzten 7 Tagen"),
        (1, True, "2 Sitzungen am letzten Tag, 1 Eindruck"),
    ],
)
def test_summary_without_the_model_has_the_language_of_the_interface(
    conn, create, settings, days, has_impression, title
):
    _correction(conn, settings)
    _conversation(conn, "はい。")
    if has_impression:
        add_text(conn, "いらっしゃいませ", "text", "")
    report = create(FakeLLMClient(fail={"LearningFocus"}), language="de", days=days, points=5)
    assert report["title"] == title
    assert report["notification"].startswith("Wiederholen: ")
    assert report["result"]["problem"] == catalogue("de").render(UNAVAILABLE_TEXT)
    assert "Neues Gespräch" in [point["topic"] for point in report["result"]["points"]]


def test_change_of_the_language_gives_a_new_summary(conn, create):
    _conversation(conn, "はい。")
    llm = FakeLLMClient()
    first = create(llm)
    assert create(llm, language="de")["id"] != first["id"]
    assert len(llm.calls) == 2


def test_summary_without_the_model_is_replaced_later(conn, create):
    _conversation(conn, "はい。")
    failing = FakeLLMClient(fail={"LearningFocus"})
    local = create(failing)
    assert create(failing)["id"] == local["id"]
    report = create()
    assert (report["id"], report["source"]) == (local["id"], "model")
    assert conn.execute("SELECT COUNT(*) FROM focus_reports").fetchone()[0] == 1


def test_points_of_a_replaced_summary_stay_closed(conn, create):
    _conversation(conn, "はい。")
    _lookup(conn)
    failing = FakeLLMClient(fail={"LearningFocus"})
    before = create(failing)["result"]["points"]
    assert len({point["uid"] for point in before}) == len(before) == 2
    assert create(failing)["result"]["points"] == before


@pytest.mark.parametrize("field", ["topic", "reason"])
def test_unusable_answer_gives_a_summary(conn, create, field):
    _conversation(conn, "はい。")
    answer = learning_focus()
    for point in answer.points:
        setattr(point, field, " ")
    llm = FakeLLMClient({LearningFocus: lambda: answer})
    report = create(llm)
    assert (report["source"], report["result"]["problem"]) == ("local", str(UNUSABLE))
    assert len(llm.calls) == 2


def test_missing_title_and_long_notification(conn, create):
    _conversation(conn, "はい。")
    answer = learning_focus().model_copy(update={"title": " ", "notification": "a " * 300})
    report = create(FakeLLMClient({LearningFocus: lambda: answer}))
    assert report["title"] == "Particle に, Negative past"
    assert len(report["notification"]) == 200
    answer.notification = ""
    assert create(FakeLLMClient({LearningFocus: lambda: answer}), days=8) == report
    report = create(FakeLLMClient({LearningFocus: lambda: answer}), points=2)
    assert report["notification"] == review_text("Particle に, Negative past")


@pytest.mark.parametrize("notification", ["Particles.", "particles", "「Particles」。"])
def test_notification_does_not_repeat_the_title(conn, create, notification):
    chat = _conversation(conn, "学校行く。")
    answer = learning_focus(chat).model_copy(update={"title": "「Particles」", "notification": notification})
    report = create(FakeLLMClient({LearningFocus: lambda: answer}))
    assert (report["title"], report["notification"]) == ("Particles", review_text("Particle に, Negative past"))


def test_lookups_do_not_displace_other_sessions(conn, create, settings):
    corrected = _correction(conn, settings)
    _changed(conn, corrected, "-1 day")
    for _ in range(30):
        _lookup(conn, *("違いは何ですか。" * 40 for _ in range(5)))
    llm = FakeLLMClient()
    create(llm, max_sessions=1)
    first, *words = _sent(llm)
    assert first["session"] == corrected
    assert 1 < len(words) <= MAX_LOOKUPS
    assert all(word["word"]["term"] == "居酒屋" and word["questions"] for word in words)
    assert sum(len(json.dumps(word, ensure_ascii=False)) for word in words) <= LOOKUPS.characters


def test_dictionary_can_be_left_out(conn, create):
    _lookup(conn)
    assert create(kinds=(Kind.CONVERSATION,)) is None


def _point(**values) -> LearningPoint:
    fields = {"topic": "居酒屋", "reason": "よく使う言葉です。", "example": "居酒屋に行く。", "exercise": "文を作る。"}
    return LearningPoint(**(fields | {"sessions": []} | values))


def _answer(*points, words=(), title="t", notification="n") -> FakeLLMClient:
    """A model that answers with these points and words, given as (session, exercise)."""
    chosen = [WordToReview(session=session, exercise=exercise) for session, exercise in words]
    answer = LearningFocus(title=title, notification=notification, points=list(points), words=chosen, impressions=[])
    return FakeLLMClient({LearningFocus: lambda: answer})


def _search(conn, term, reading) -> int:
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    entry = LOOKUP_RESULT["entries"][0] | {"term": term, "reading": reading}
    lookups.add_lookup(conn, session_id, "?", {"entries": [entry]})
    return session_id


def test_chosen_word_gets_its_entry(conn, create):
    first, second = _lookup(conn), _lookup(conn)
    words = [(second, "居酒屋で注文する文を作ってください。"), (first, "二つ目。"), (99, "ない。")]
    [point] = without_uids(create(_answer(words=words))["result"]["points"])
    assert point == {
        "topic": "居酒屋",
        "reason": "酒を飲ませる店。 第二の意味。",
        "example": "友達と居酒屋で飲みました。",
        "exercise": "居酒屋で注文する文を作ってください。",
        "sessions": [second, first],
    }


@pytest.mark.parametrize(
    "exercise", ["Write a sentence.", "居酒屋（bar）で文を作る。", "「行く」は go です。", "бар です。"]
)
def test_exercise_in_another_language_is_left_out(conn, create, exercise):
    [point] = create(_answer(words=[(_lookup(conn), exercise)]))["result"]["points"]
    assert (point["topic"], point["exercise"]) == ("居酒屋", "")


@pytest.mark.parametrize(
    "values",
    [
        {"topic": "Vocabulary", "reason": "You looked up 居酒屋, which means a pub."},
        {"topic": "Going out", "exercise": "Say: I go to an izakaya (居酒屋, pub)."},
        {"topic": "Vocabulary", "reason": "This word means a pub."},  # named by the example
        {"topic": "いざかや", "reason": "It means a pub."},
        {"topic": "Word for a pub"},
        {"reason": "居酒屋は Bar です。"},
        {"reason": "居酒屋という言葉は японский бар です。"},
    ],
)
def test_point_that_could_translate_a_word_is_replaced(conn, create, values):
    session_id = _lookup(conn)
    [point] = create(_answer(_point(**values), _point(**values)))["result"]["points"]
    assert (point["topic"], point["reason"]) == ("居酒屋", "酒を飲ませる店。 第二の意味。")
    assert point["sessions"] == [session_id]


@pytest.mark.parametrize(
    ("term", "reading", "reason", "is_replaced"),
    [
        ("わかる", "わかる", "わかります means to understand.", True),
        ("食べる", "たべる", "たべました means ate.", True),
        ("食べる", "たべる", "毎日食べます means to eat every day.", True),
        ("様々", "さまざま", "様々な means various.", True),
        ("映画", "えいが", "You said えいごで.", False),
        ("食べる", "たべる", "You read 食事.", False),
        ("木", "き", "You read 木曜日 and ときどき.", False),
        ("に", "に", "You forgot に.", False),
        ("使用", "しよう", "这里应该使用「に」。", False),
        ("使用", "しよう", "你查了「使用」，意思是用。", True),
        ("勿体無い", "もったいない", "你查了もったいない，意思是可惜。", True),
    ],
)
def test_forms_of_a_word(conn, create, term, reading, reason, is_replaced):
    _search(conn, term, reading)
    chat = _conversation(conn, "はい。")
    [point] = create(_answer(_point(topic="Other", reason=reason, sessions=[chat])))["result"]["points"]
    assert (point["topic"] == term) is is_replaced


def test_translated_example_is_replaced(conn, create):
    _lookup(conn)
    chat = _conversation(conn, "はい。")
    values = {"topic": "Particle に", "reason": "You forgot に.", "exercise": "", "sessions": [chat]}
    kept, replaced = (_point(example=text, **values) for text in ("居酒屋に行く。", "居酒屋に行く。(I go to a pub.)"))
    assert [point["topic"] for point in create(_answer(kept, replaced))["result"]["points"]] == [
        "Particle に",
        "居酒屋",
    ]


def test_point_that_links_a_word_and_a_correction_becomes_two(conn, create, settings):
    word, correction = _lookup(conn), _correction(conn, settings)
    point = _point(topic="Vocabulary", reason="It means a pub.", sessions=[correction, word])
    report = create(_answer(point, title="Review the word for a pub"))
    assert [item["sessions"] for item in report["result"]["points"]] == [[correction], [word]]
    assert "pub" not in json.dumps(report)


def test_quoted_corrections_are_kept(conn, create, settings):
    _search(conn, "行く", "いく")
    correction = _correction(conn, settings)
    past = _point(topic="Negative past", reason="行かないでした (did not go) is wrong.", sessions=[correction])
    [first, second] = create(_answer(past, past), points=2)["result"]["points"]
    assert (first["topic"], first["reason"]) == ("行かないでした → 行きませんでした", "過去の否定の形です。")
    assert second["topic"] != first["topic"]
    assert second["sessions"] == [correction]


def test_points_in_japanese_are_unchanged(conn, create):
    _lookup(conn)
    points = [_point(topic="助詞「に」", reason="「居酒屋行く」と書きました。")]
    assert without_uids(create(_answer(*points))["result"]["points"]) == [point.model_dump() for point in points]


def test_other_points_come_before_the_words(conn, create):
    numbers = [_search(conn, term, reading) for term, reading in (("傘", "かさ"), ("駅", "えき"), ("店", "みせ"))]
    chat = _conversation(conn, "学校行く。")
    points = [_point(topic="Words", reason="傘, 駅 and 店 mean umbrella and so on."), *learning_focus(chat).points]
    report = create(_answer(*points, words=[(numbers[2], "")], title="Words like umbrella"))
    assert [point["topic"] for point in report["result"]["points"]] == ["Particle に", "Negative past", "店"]
    assert report["title"] == "Particle に, Negative past, 店"


@pytest.mark.parametrize("text", ["Learn いざかや, a pub.", "Review the word for a pub.", "Учите 居酒屋 (бар)"])
def test_title_and_notification_do_not_translate_a_word(conn, create, text):
    report = create(_answer(words=[(_lookup(conn), "")], title=text, notification=text))
    assert (report["title"], report["notification"]) == ("居酒屋", review_text("居酒屋"))


def test_title_without_words_is_kept_next_to_lookups(conn, create):
    _lookup(conn)
    chat = _conversation(conn, "学校行く。")
    report = create(FakeLLMClient({LearningFocus: lambda: learning_focus(chat)}))
    assert report["title"] == "Particles and past forms"


def test_summary_without_the_model_shows_the_definition(conn, create):
    _lookup(conn)
    [point] = create(FakeLLMClient(fail={"LearningFocus"}))["result"]["points"]
    assert (point["topic"], point["reason"]) == ("居酒屋", "酒を飲ませる店。 第二の意味。")


def _solved(solution="に", **values) -> SolvedPoint:
    fields: dict[str, Any] = {"topic": "Particle に", "reason": "You forgot に.", "example": "学校に行きます。"}
    fields |= {"exercise": "Fill the gap: 学校_行きます。", "sessions": []}
    return SolvedPoint(**(fields | values), solution=solution)


def _solved_focus(*points, words=()) -> SolvedFocus:
    return SolvedFocus(title="に", notification="Practise に.", points=list(points), words=list(words), impressions=[])


def _answers(*answers) -> FakeLLMClient:
    return FakeLLMClient(dict.fromkeys((LearningFocus, SolvedFocus), iter(answers).__next__))


@pytest.mark.level("N5")
@pytest.mark.parametrize(
    "values",
    [
        {"solution": " "},
        {"example": "図書館で難しい議論をします。"},
        {"example": "I go to school."},
        {"reason": "「に」がありません。"},
    ],
)
def test_point_that_does_not_fit_the_level_is_requested_again(conn, create, values):
    _conversation(conn, "学校行きます。")
    llm = _answers(_solved_focus(_solved(**values)), _solved_focus(_solved()))
    [point] = create(llm)["result"]["points"]
    assert (point["solution"], point["reason"], point["example"]) == ("に", "You forgot に.", "学校に行きます。")
    assert len(llm.calls) == 2


@pytest.mark.parametrize(
    ("reason", "requests"),
    [
        ("In session {}, you forgot に.", 2),
        ("In den Sitzungen Nr. {} und 99 fehlt に.", 2),
        ("세션 {}에서 조사를 빠뜨렸습니다.", 2),
        ("セッション{}で「に」を忘れました。", 2),
        ("In session number {}, you forgot に.", 2),
        ("Na sessão n.º {} faltou に.", 2),
        ("세션 번호 {}에서 조사를 빠뜨렸습니다.", 2),
        ("세션에서 {}번 조사를 빠뜨렸습니다.", 1),
        ("セッションでは{}回「に」を忘れました。", 1),
        ("You should assess {} sentences with に.", 1),
        ("In session 99, you forgot に.", 1),  # no session of the learner
        ("You forgot に {} times in this session.", 1),
    ],
)
def test_numbers_of_sessions_are_not_shown(conn, create, reason, requests):
    chat = _conversation(conn, "学校行く。")
    point = _point(reason="You forgot に in the conversation.")
    answers = (
        learning_focus().model_copy(update={"points": [item]})
        for item in (
            point.model_copy(update={"reason": reason.format(chat)}),
            point,
        )
    )
    llm = _answers(*answers)
    create(llm, language="ja" if "忘" in reason else "en")
    assert len(llm.calls) == requests


@pytest.mark.parametrize(("example", "shown"), [("「駅に着く。」", "駅に着く。"), ("I go to school.", "")])
def test_only_japanese_examples_are_shown(conn, create, example, shown):
    _conversation(conn, "学校行きます。")
    [point] = create(_answer(_point(topic="Particle に", example=example)))["result"]["points"]
    assert point["example"] == shown


@pytest.mark.level("N5")
def test_points_count_more_than_the_level(conn, create):
    _conversation(conn, "学校行きます。")
    first = _solved_focus(_solved(), _solved(solution="", topic="Particle で"))
    assert len(create(_answers(first, _solved_focus(_solved())))["result"]["points"]) == 2


@pytest.mark.level("N5")
def test_kanji_of_the_sessions_are_known(conn, create):
    _conversation(conn, "図書館で難しい議論をします。")
    llm = _answers(_solved_focus(_solved(example="図書館で議論をします。")))
    create(llm)
    assert len(llm.calls) == 1


def _explained_word(conn, explanation) -> int:
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    entry: LookupEntry = {**LOOKUP_RESULT["entries"][0], "explanation": explanation}
    lookups.add_lookup(conn, session_id, "a bar", {"entries": [entry]})
    return session_id


@pytest.mark.level("N5")
def test_word_with_the_explanation_and_a_solution(conn, create):
    number = _explained_word(conn, "A bar that serves food.")
    word = SolvedWord(session=number, exercise="How do you say pub?", solution="いざかや")
    [point] = create(_answers(_solved_focus(words=[word])))["result"]["points"]
    assert (point["reason"], point["exercise"], point["solution"]) == (
        "A bar that serves food.",
        "How do you say pub?",
        "いざかや",
    )


@pytest.mark.parametrize(("explanation", "is_shown"), [("A bar.", False), ("お酒を飲む店です。", True)])
def test_stored_explanation_of_a_word_if_explanations_are_japanese(conn, create, explanation, is_shown):
    number = _explained_word(conn, explanation)
    llm = _answer(words=[(number, "文を作ってください。")])
    [point] = create(llm)["result"]["points"]
    assert (explanation in point["reason"], explanation in str(_sent(llm))) == (is_shown, is_shown)


@pytest.mark.level("N3")
def test_japanese_solution_can_contain_a_looked_up_word(conn, create):
    number = _conversation(conn, "学校行きます。")
    _search(conn, "学校", "がっこう")
    solved = _solved("学校に行きます。", exercise="Write it again.", sessions=[number])
    [point] = create(_answers(_solved_focus(solved)))["result"]["points"]
    assert (point["topic"], point["solution"]) == ("Particle に", "学校に行きます。")


@pytest.mark.level("N5")
def test_kanji_of_solutions_are_checked(conn, create):
    _conversation(conn, "はい。")
    llm = _answers(_solved_focus(_solved("図書館で議論をします。")), _solved_focus(_solved()))
    create(llm)
    assert len(llm.calls) == 2
