"""Impressions in the learning focus: selection, status, points of the model and the report without it."""

import json
from dataclasses import replace

import pytest

from jl_teacher.images import ImageData
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.schemas.focus import (
    ImpressionPoint,
    LearningFocus,
    LearningPoint,
    SolvedFocus,
    SolvedImpression,
    SolvedPoint,
)
from jl_teacher.repository import impressions, messages, sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.focus_request import IMPRESSIONS, MAX_IMPRESSIONS
from jl_teacher.services.impressions import add_photo, add_text, change, focus_state, practise_again
from jl_teacher.services.learning import create_focus
from jl_teacher.settings_store import FocusSettings
from tests.fakes import PNG, FakeLLMClient, review_text, without_uids

LAST_ORDER = "ラストオーダーのお時間です"


def _points(*numbers, **values) -> list[ImpressionPoint]:
    """One point for each session."""
    fields = {
        "topic": "お時間です",
        "reason": "終わりの時間を伝える言い方です。",
        "example": "閉店のお時間です。",
        "exercise": "店員になって言ってください。",
    }
    return [ImpressionPoint(sessions=[number], **(fields | values)) for number in numbers]


def _llm(*chosen, points=(), title="今日の表現です", notification="表現を練習しましょう。") -> FakeLLMClient:
    answer = LearningFocus(
        title=title, notification=notification, points=list(points), words=[], impressions=list(chosen)
    )
    return FakeLLMClient({LearningFocus: lambda: answer})


@pytest.fixture
def create(conn, settings):
    """`create(llm, points=3)` creates a report."""

    def run(llm, **options):
        return create_focus(conn, Assistant(llm, replace(settings, focus=FocusSettings(**options))))

    return run


def _text(conn, text=LAST_ORDER, note="", source="text") -> int:
    return add_text(conn, text, source, note)


def _chat(conn, text="学校行く。") -> int:
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    messages.add_message(conn, session_id, "user", text)
    return session_id


def _state(conn, session_id):
    impression = impressions.get_impression(conn, session_id)
    assert impression
    state = focus_state(conn, session_id, impression)
    return state["status"], state["report"]


def _sent(llm) -> list[dict]:
    return json.loads(llm.calls[-1][1][1]["content"])


def _grammar(*numbers, **values) -> LearningPoint:
    fields = {"topic": "Particle に", "reason": "You forgot に.", "example": "駅に行く。", "exercise": "Write."}
    return LearningPoint(sessions=list(numbers), **(fields | values))


def test_impression_is_used_once(conn, create):
    chat, number = _chat(conn), _text(conn, note="restaurant", source="voice")
    assert _state(conn, number) == ("waiting", None)
    llm = _llm(*_points(number))
    report = create(llm)
    sent = {"session": number, "function": "impression", "source": "voice", "text": LAST_ORDER, "note": "restaurant"}
    assert _sent(llm)[1] == sent
    assert [point["sessions"] for point in report["result"]["points"]] == [[number]]
    assert report["offered"] == {str(number): 1}
    assert _state(conn, number) == ("used", report["id"])
    assert create(llm) == report
    assert len(llm.calls) == 1
    messages.add_message(conn, chat, "user", "駅行く。")
    create(llm)
    assert [session["session"] for session in _sent(llm)] == [chat]


def test_impression_without_other_sessions(conn, create):
    number = _text(conn)
    llm = _llm(*_points(number))
    assert create(llm)["title"] == "今日の表現です"
    assert create(llm) is None


def test_old_impressions_wait(conn, create):
    number = _text(conn)
    conn.execute("UPDATE sessions SET created_at = '2020-01-01 10:00:00', updated_at = '2020-01-01 10:00:00'")
    assert create(_llm(*_points(number)))["offered"] == {str(number): 1}


def test_five_impressions_with_three_points(conn, create):
    _chat(conn)
    numbers = [_text(conn, f"{number}番の表現") for number in range(5)]
    first = create(_llm(*_points(*numbers[:3])))
    second = create(_llm(*_points(*numbers[3:])))
    assert second["id"] != first["id"]
    assert set(second["offered"]) == {str(number) for number in numbers[3:]}
    assert [_state(conn, number) for number in numbers] == [("used", first["id"])] * 3 + [("used", second["id"])] * 2


def test_three_offers_without_use(conn, create):
    chat, number = _chat(conn), _text(conn)
    llm = _llm(points=[_grammar(chat)])
    for _ in range(3):
        assert _state(conn, number)[0] == "waiting"
        create(llm)
    assert _state(conn, number)[0] == "unused"
    assert create(llm)["id"] == 3
    assert len(llm.calls) == 3


@pytest.mark.parametrize("is_changed", [True, False])
def test_change_and_practise_again(conn, create, is_changed):
    number = _text(conn)
    create(_llm(*_points(number)))
    impression = impressions.get_impression(conn, number)
    assert impression
    if is_changed:
        change(conn, number, impression, None, "in a bar")
    else:
        practise_again(conn, number, impression)
    assert _state(conn, number) == ("waiting", None)
    assert create(_llm(*_points(number)))["offered"] == {str(number): 2}


def test_rarely_offered_and_new_impressions_come_first(conn, create):
    old = [_text(conn, f"{number}番の表現") for number in range(MAX_IMPRESSIONS)]
    llm = _llm(points=[_grammar()])
    create(llm)
    new = [_text(conn, f"新しい表現{number}") for number in range(2)]
    create(llm)
    assert [session["session"] for session in _sent(llm)] == [new[1], new[0], *reversed(old[2:])]


def test_only_impressions_in_the_request_count_as_offered(conn, create):
    numbers = [_text(conn, f"{number}番" + "あ" * 1000, "い" * 500) for number in range(MAX_IMPRESSIONS)]
    llm = _llm(points=[_grammar()])
    report = create(llm)
    assert len(llm.calls[0][1][1]["content"]) <= IMPRESSIONS.characters
    assert set(report["offered"]) == {str(session["session"]) for session in _sent(llm)}
    assert 1 < len(report["offered"]) < len(numbers)


def test_unread_photo_is_not_offered(conn, create):
    number = add_photo(conn, ImageData(PNG, "image/png"), "")
    assert _state(conn, number) == ("unread", None)
    assert create(_llm()) is None


def test_photo_with_description(conn, create):
    number = add_photo(conn, ImageData(PNG, "image/png"), "")
    impressions.set_reading(conn, number, "", "赤い自転車です。")
    llm = _llm(*_points(number, reason="A red bicycle.", topic="Bicycle"))
    [point] = create(llm)["result"]["points"]
    assert _sent(llm)[0]["content"] == "赤い自転車です。"
    assert (point["topic"], point["reason"]) == ("New impression", "赤い自転車です。")


def test_one_place_is_reserved(conn, create):
    chat, number = _chat(conn), _text(conn)
    grammar = [_grammar(chat, topic=f"Particle {name}") for name in "にでを"]
    report = create(_llm(*_points(number), points=grammar), points=3)
    assert [point["topic"] for point in report["result"]["points"]] == ["Particle に", "Particle で", "お時間です"]


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"topic": "Last order"}, {"topic": LAST_ORDER}),
        ({"reason": "It means last order."}, {"reason": ""}),
        ({"reason": "これは go です。"}, {"reason": ""}),
        ({"example": "閉店です。 We close."}, {"example": ""}),
        ({"exercise": "Say it."}, {"exercise": ""}),
        ({"reason": "OPENと書いてあります。"}, {"reason": ""}),
    ],
)
def test_other_languages_are_left_out(conn, create, values, expected):
    number = _text(conn)
    [point] = create(_llm(*_points(number, **values)))["result"]["points"]
    assert {name: point[name] for name in expected} == expected


def test_words_of_the_impression_are_allowed(conn, create):
    number = _text(conn, "本日OPEN")
    [point] = create(_llm(*_points(number, reason="「OPEN」は店が開くことです。")))["result"]["points"]
    assert point["reason"] == "「OPEN」は店が開くことです。"


@pytest.mark.parametrize("is_linked", [True, False])
def test_other_points_do_not_translate_an_impression(conn, create, is_linked):
    chat, number = _chat(conn), _text(conn)
    reason = "It means last call." if is_linked else f"You heard {LAST_ORDER}, last call."
    report = create(_llm(points=[_grammar(chat, *([number] if is_linked else []), reason=reason)], title="Last call"))
    [point] = report["result"]["points"]
    assert (point["topic"], point["sessions"]) == (LAST_ORDER, [number])
    assert (report["title"], report["notification"]) == (LAST_ORDER, "表現を練習しましょう。")


def test_unknown_sessions_are_ignored(conn, create):
    chat, _ = _chat(conn), _text(conn)
    report = create(_llm(*_points(chat, 99), points=[_grammar(chat)]))
    assert [point["topic"] for point in report["result"]["points"]] == ["Particle に"]


def test_report_without_the_model(conn, create):
    _chat(conn)
    first, second = _text(conn), _text(conn, "お先に失礼します")
    failing = FakeLLMClient(fail={"LearningFocus"})
    report = create(failing, points=2)
    assert report["title"] == "1 session in the last 7 days, 2 impressions"
    assert [point["topic"] for point in report["result"]["points"]] == ["お先に失礼します", LAST_ORDER]
    assert [_state(conn, number)[0] for number in (first, second)] == ["waiting", "waiting"]
    assert create(failing, points=2)["id"] == report["id"]
    replaced = create(_llm(*_points(first)), points=2)
    assert (replaced["id"], replaced["source"]) == (report["id"], "model")


def test_impressions_without_a_place_keep_waiting(conn, create):
    chat = _chat(conn)
    numbers = [_text(conn, f"{number}番の表現") for number in range(5)]
    grammar = [_grammar(chat, topic=f"Particle {name}") for name in "にでを"]
    for _ in numbers:
        waiting = [number for number in numbers if _state(conn, number)[0] == "waiting"]
        create(_llm(*_points(*waiting), points=grammar), points=3)
    assert {_state(conn, number)[0] for number in numbers} == {"used"}


@pytest.mark.parametrize(
    ("text", "topic", "reason"),
    [
        ("空車", "Signs", "空車 means vacant taxi."),
        ("お冷", "Water", "お冷 is cold water."),
        ("トイレ", "Signs", "トイレ is a toilet."),
        ("すみません、" + LAST_ORDER, "Phrase", LAST_ORDER + " means last call."),
        (LAST_ORDER, "ラストオーダー", "It means last call."),
    ],
)
def test_short_quotes_are_not_translated(conn, create, text, topic, reason):
    chat, number = _chat(conn), _text(conn, text)
    llm = _llm(points=[_grammar(chat, topic=topic, reason=reason)], title=f"{text}: a sign", notification=reason)
    report = create(llm)
    assert [point["sessions"] for point in report["result"]["points"]] == [[number]]
    assert (report["title"], report["notification"]) == (text, review_text(text))


def test_grammar_points_stay_beside_an_impression(conn, create):
    chat, _ = _chat(conn), _text(conn, "駅に行くバスはありますか")
    grammar = _grammar(chat, reason="You wrote 学校行く without に.")
    report = create(_llm(points=[grammar]))
    assert without_uids(report["result"]["points"]) == [grammar.model_dump()]


def test_point_without_an_explanation_is_not_used(conn, create):
    chat, number = _chat(conn), _text(conn)
    chosen = _points(number, reason="Suicaです。", example="Go.", exercise="Say it.")
    report = create(_llm(*chosen, points=[_grammar(chat)]))
    assert [point["sessions"] for point in report["result"]["points"]] == [[chat]]
    assert _state(conn, number)[0] == "waiting"


def test_two_letter_translations(conn, create):
    number = _text(conn, "お先に")
    point = _grammar(number, topic="お先に", reason="先に帰る時に言います。", exercise="", example="お先に。(go)")
    report = create(_llm(points=[point], notification="「お先に」は go です。"))
    assert report["result"]["points"][0]["example"] == ""
    assert "go" not in report["notification"]


def test_full_width_letters_of_the_impression(conn, create):
    number = _text(conn, "本日ＯＰＥＮ")
    [point] = create(_llm(*_points(number, reason="「OPEN」は店が開くことです。")))["result"]["points"]
    assert point["reason"] == "「OPEN」は店が開くことです。"


@pytest.mark.level("N5")
def test_impression_is_explained_in_the_language_of_the_interface(conn, settings):
    number = _text(conn, "おじかんです")
    values = {"topic": "おじかんです", "reason": "A polite way to say that time is up.", "example": "おじかんです。"}
    point = SolvedImpression(**values, exercise="Say it in a shop.", sessions=[number], solution="おじかんです。")
    answer = SolvedFocus(title="t", notification="n", points=[], words=[], impressions=[point])
    llm = FakeLLMClient({SolvedFocus: lambda: answer})
    [shown] = create_focus(conn, Assistant(llm, settings))["result"]["points"]
    assert (shown["reason"], shown["solution"]) == (values["reason"], "おじかんです。")
    assert len(llm.calls) == 1


def _solved(kind, **values):
    fields = {"topic": "に", "reason": "に is missing.", "example": "ここにいます。", "exercise": "Say it."}
    return kind(**(fields | values), solution="に")


@pytest.mark.level("N5")
def test_impressions_count_more_than_other_points(conn, settings):
    number = _text(conn, "おじかんです")
    unreadable = _solved(SolvedImpression, sessions=[number], example="議論の時間です。")
    others = [_solved(SolvedPoint, sessions=[])] * 2
    answers = iter(
        SolvedFocus(title="t", notification="n", points=others, words=[], impressions=chosen)
        for chosen in ([unreadable], [])
    )
    llm = FakeLLMClient({SolvedFocus: answers.__next__})
    points = create_focus(conn, Assistant(llm, settings))["result"]["points"]
    assert len(llm.calls) == 2
    assert [number] in [point["sessions"] for point in points]


def test_photo_without_text_and_a_foreign_description_keeps_its_name(conn, create):
    number = add_photo(conn, ImageData(PNG, "image/png"), "")
    impressions.set_reading(conn, number, "", "A bicycle.")
    sessions.rename_session(conn, number, "自転車")
    llm = _llm(*_points(number))
    create(llm)
    assert _sent(llm)[0]["content"] == "自転車"
