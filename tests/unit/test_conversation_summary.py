"""Summary of a conversation. `session_id` is a conversation in which the learner said ORDER and MEET."""

import json
from dataclasses import replace

import pytest

from jl_teacher import config
from jl_teacher.levels import DEFAULT_LEVEL, PROFILES
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.summary import ConversationSummary, TranslatedExpression, TranslatedSummary
from jl_teacher.repository import conversations, messages, sessions, summaries
from jl_teacher.repository.messages import NOT_UNDERSTOOD, AskedHelp
from jl_teacher.repository.sessions import Kind
from jl_teacher.services import conversation_summary
from jl_teacher.services.conversation_summary import ConversationChangedError, NothingToSummarizeError, resume, wrap_up
from tests.errors import raises
from tests.fakes import (
    PARTNER_REPLY,
    FakeLLMClient,
)
from tests.fakes import conversation_summary as summary
from tests.fakes import phrase_correction as wrong
from tests.fakes import useful_expression as useful

ORDER = "注文お願いします。"
MEET = "友達と、駅に会う予定です！"


@pytest.fixture
def session_id(conn) -> int:
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    conversations.set_situation(conn, session_id, "ラーメン屋で食事する", "客", "店員")
    for text in (ORDER, MEET):
        messages.add_message(conn, session_id, "user", text)
        messages.add_message(conn, session_id, "assistant", PARTNER_REPLY)
    return session_id


def _llm(*answers):
    """Answers with the given summaries in order."""
    remaining = iter(answers)
    return FakeLLMClient(responses={ConversationSummary: lambda: next(remaining)})


def _result(conn, settings, session_id, *answers):
    """The stored summary and the number of requests."""
    llm = _llm(*answers)
    wrap_up(conn, Assistant(llm, settings), session_id)
    return summaries.get_summary(conn, session_id), len(llm.calls)


def _limit(monkeypatch, **values):
    """Replace the limits of the default level."""
    profile = PROFILES[DEFAULT_LEVEL]
    limited = replace(profile, summary=replace(profile.summary, **values))
    monkeypatch.setattr(config, "PROFILES", {DEFAULT_LEVEL: limited})


def _quotes(result):
    return [item["quote"] for item in result["corrections"]]


def test_summary_is_requested_and_stored(conn, settings, session_id):
    llm = _llm(summary())
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert summaries.get_summary(conn, session_id) == {
        "overview": "店でラーメンを注文しました。",
        "corrections": [
            {"category": "grammar", "quote": "駅に会う", "better": "駅で会う", "explanation": "場所は「で」です。"}
        ],
        "expressions": [{"phrase": "お会計をお願いします。", "usage": "店でお金を払う時に使います。"}],
        "is_partial": False,
        "is_flawless": False,
    }
    system, request = llm.calls[0][1]
    assert "learner_role: 客\npartner_role: 店員" in system["content"]
    assert json.loads(request["content"]) == [
        {"speaker": "learner", "text": ORDER},
        {"speaker": "partner", "text": PARTNER_REPLY},
        {"speaker": "learner", "text": MEET},
        {"speaker": "partner", "text": PARTNER_REPLY},
    ]


def _help(conn, session_id, text, *suggestions, chosen=None):
    """Store that these sentences were suggested for the message."""
    [message] = [item for item in messages.list_messages(conn, session_id) if item["content"] == text]
    asked: AskedHelp = {"kind": "ideas", "wish": "", "suggestions": list(suggestions), "chosen": chosen}
    messages.set_help(conn, message["id"], {"asked": asked})


def test_suggested_lines_are_marked_in_the_request(conn, settings, session_id):
    _help(conn, session_id, ORDER, "はい。", "注文お願いします")
    _help(conn, session_id, MEET, "友達と会う予定です。")
    llm = _llm(summary())
    wrap_up(conn, Assistant(llm, settings), session_id)
    lines = json.loads(llm.calls[0][1][1]["content"])
    assert [line.get("suggested", False) for line in lines] == [True, False, False, False]


@pytest.mark.parametrize(
    ("suggestion", "chosen", "quotes"),
    [
        (MEET, None, []),
        ("駅に会う。", None, []),  # a part of the message
        ("友達と駅に会うんです。", 0, []),  # the learner changed another part
        ("友達と駅に会うんです。", None, ["駅に会う"]),  # not used, although it contains the same words
        ("駅前で会う。", 0, ["駅に会う"]),  # the learner changed this part
        ("友達と", None, ["駅に会う"]),
    ],
)
def test_suggested_phrases_are_no_mistakes(conn, settings, session_id, suggestion, chosen, quotes):
    _help(conn, session_id, MEET, suggestion, chosen=chosen)
    result, _ = _result(conn, settings, session_id, summary())
    assert (_quotes(result), result["is_flawless"]) == (quotes, not quotes)


def test_correction_of_a_suggested_phrase_causes_no_second_request(conn, settings, session_id):
    _help(conn, session_id, MEET, MEET)
    result, requests = _result(conn, settings, session_id, summary(corrections=[wrong(better="")]))
    assert (result["corrections"], requests) == ([], 1)


def test_mistake_next_to_a_suggested_sentence_with_the_same_words(conn, settings, session_id):
    text = "駅に会う。いつも駅に会う。"
    messages.add_message(conn, session_id, "user", text)
    messages.add_message(conn, session_id, "assistant", PARTNER_REPLY)
    _help(conn, session_id, MEET, MEET)
    _help(conn, session_id, text, "いつも駅に会う。")
    assert _quotes(_result(conn, settings, session_id, summary())[0]) == ["駅に会う"]


@pytest.mark.parametrize(
    ("reply", "quotes"),
    [(MEET, []), ("駅に会う", ["駅に会う"])],  # a part can be a keyword for a sentence of the learner
)
def test_suggested_answers_of_the_partner(conn, settings, session_id, reply, quotes):
    answered = messages.list_messages(conn, session_id)[1]["id"]
    messages.set_help(conn, answered, {"replies": [reply]})
    llm = _llm(summary())
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert _quotes(summaries.get_summary(conn, session_id)) == quotes
    lines = json.loads(llm.calls[0][1][1]["content"])
    assert lines[2].get("suggested", False) == (not quotes)


@pytest.mark.parametrize(("said", "quotes"), [("駅に会う。", []), ("友達と駅に会う。", ["駅に会う"])])
def test_sentence_that_the_app_translated(conn, settings, session_id, said, quotes):
    messages.add_message(conn, session_id, "user", "We meet at the station")
    answer = messages.add_message(conn, session_id, "assistant", NOT_UNDERSTOOD)
    messages.set_help(conn, answer, {"how_to_say": "駅に会う"})
    messages.add_message(conn, session_id, "user", said)
    messages.add_message(conn, session_id, "assistant", PARTNER_REPLY)
    _help(conn, session_id, MEET, MEET)
    assert _quotes(_result(conn, settings, session_id, summary())[0]) == quotes


def test_suggested_phrase_that_was_also_said_without_help(conn, settings, session_id):
    _help(conn, session_id, MEET, MEET)
    messages.add_message(conn, session_id, "user", "駅に会う。")
    messages.add_message(conn, session_id, "assistant", PARTNER_REPLY)
    assert _quotes(_result(conn, settings, session_id, summary())[0]) == ["駅に会う"]


def test_closed_conversation_is_not_requested_again(conn, settings, session_id):
    first, _ = _result(conn, settings, session_id, summary())
    assert _result(conn, settings, session_id) == (first, 0)


@pytest.mark.parametrize("corrections", [[], [wrong(category="unnatural")], [wrong(sounds_same=True)]])
def test_conversation_without_errors_is_flawless(conn, settings, session_id, corrections):
    result, requests = _result(conn, settings, session_id, summary(corrections=corrections))
    assert result["is_flawless"]
    assert requests == 1


@pytest.mark.parametrize(
    "correction",
    [
        wrong(quote="会う", better="合う", sounds_same=True),
        wrong(quote="予定", better="予定。"),
        wrong(quote="です", better="デス"),
    ],
)
def test_differences_that_nobody_hears_are_left_out(conn, settings, session_id, correction):
    result, requests = _result(conn, settings, session_id, summary(corrections=[correction, wrong()]))
    assert (_quotes(result), requests) == (["駅に会う"], 1)


@pytest.mark.parametrize("quote", ["友達と駅に会う", "「駅に会う」", "駅ニ会う"])
def test_quote_can_differ_in_what_nobody_hears(conn, settings, session_id, quote):
    result, requests = _result(conn, settings, session_id, summary(corrections=[wrong(quote=quote)]))
    assert (_quotes(result), requests) == ([quote], 1)


UNUSABLE = [
    wrong(quote="学校に会う"),
    wrong(quote="ご注文は何に"),  # said by the partner
    wrong(quote="お願いします。友達と"),  # from two messages
    wrong(quote="。"),
    wrong(better=""),
    wrong(better="at the station"),
    wrong(explanation="The particle marks the place."),
]


@pytest.mark.parametrize("correction", UNUSABLE)
def test_unusable_correction_is_reported_and_left_out(conn, settings, session_id, correction):
    llm = _llm(*[summary(corrections=[correction, wrong()])] * 2)
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert _quotes(summaries.get_summary(conn, session_id)) == ["駅に会う"]
    assert len(llm.calls) == 2
    assert "Your answer cannot be used" in llm.calls[1][1][-1]["content"]


@pytest.mark.parametrize("answer", [summary(corrections=[UNUSABLE[0]]), summary(overview="You ordered ramen.")])
def test_unusable_answer_is_never_shown_as_free_of_mistakes(conn, settings, session_id, answer):
    with raises(LLMError, "conversation.not_usable"):
        _result(conn, settings, session_id, answer, answer)
    assert summaries.get_summary(conn, session_id) is None


@pytest.mark.parametrize("answer", [summary(corrections=[UNUSABLE[0]]), summary(overview="You ordered ramen.")])
def test_mistakes_do_not_disappear_with_the_second_answer(conn, settings, session_id, answer):
    with raises(LLMError, "conversation.not_usable"):
        _result(conn, settings, session_id, answer, summary(corrections=[]))


UNNATURAL = wrong(category="unnatural")
UNUSABLE_UNNATURAL = wrong(category="unnatural", quote="学校に会う")


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ([UNNATURAL, UNUSABLE[-1]], [UNNATURAL, UNUSABLE[-1]]),
        ([UNNATURAL, UNUSABLE[-1]], [UNNATURAL]),
        ([UNNATURAL, UNUSABLE_UNNATURAL], [UNUSABLE[-1]]),
        ([UNNATURAL, wrong(category="unnatural", quote="予定です"), UNUSABLE_UNNATURAL], [wrong()]),
    ],
)
def test_errors_that_are_not_used_are_not_denied(conn, settings, session_id, first, second):
    result, _ = _result(conn, settings, session_id, summary(corrections=first), summary(corrections=second))
    assert {item["category"] for item in result["corrections"]} == {"unnatural"}
    assert not result["is_flawless"]


def test_only_changes_move_the_conversation_in_the_list(conn, settings, session_id):
    old = "2026-01-01 10:00:00"

    def is_moved(action):
        conn.execute("UPDATE sessions SET updated_at = ?", (old,))
        action()
        return sessions.get_session(conn, session_id)["updated_at"] != old

    assistant = Assistant(_llm(summary()), settings)
    assert is_moved(lambda: wrap_up(conn, assistant, session_id))
    assert not is_moved(lambda: wrap_up(conn, assistant, session_id))
    assert is_moved(lambda: resume(conn, session_id))
    assert not is_moved(lambda: resume(conn, session_id))


def test_answer_with_more_corrections_is_used(conn, settings, session_id):
    first = summary(corrections=[wrong(), wrong(quote="予定です", better="つもりです"), UNUSABLE[0]])
    result, _ = _result(conn, settings, session_id, first, summary())
    assert _quotes(result) == ["駅に会う", "予定です"]


def test_repeated_correction_is_listed_once(conn, settings, session_id):
    result, _ = _result(conn, settings, session_id, summary(corrections=[wrong(), wrong(quote="駅に、会う")]))
    assert _quotes(result) == ["駅に会う"]


def test_too_many_corrections_of_a_category(conn, settings, session_id, monkeypatch):
    _limit(monkeypatch, per_category=1)
    corrections = [
        wrong(),
        wrong(quote="予定です", better="つもりです"),
        wrong(category="word", quote="友達", better="同僚"),
    ]
    result, _ = _result(conn, settings, session_id, summary(corrections=corrections))
    assert _quotes(result) == ["駅に会う", "友達"]


@pytest.mark.parametrize(("limit", "quotes"), [(0, ["友達"]), (1, ["駅に会う", "友達"])])
def test_too_many_unnatural_phrases(conn, settings, session_id, monkeypatch, limit, quotes):
    _limit(monkeypatch, unnatural=limit)
    corrections = [
        wrong(category="unnatural"),
        wrong(category="unnatural", quote="予定です", better="つもりです"),
        wrong(category="word", quote="友達", better="同僚"),
    ]
    result, _ = _result(conn, settings, session_id, summary(corrections=corrections))
    assert _quotes(result) == quotes


def test_unusable_phrase_that_is_not_wanted_is_ignored(conn, settings, session_id, monkeypatch):
    _limit(monkeypatch, unnatural=0)
    answer = summary(corrections=[wrong(category="unnatural", quote="学校に会う")])
    result, requests = _result(conn, settings, session_id, answer)
    assert (result["corrections"], requests) == ([], 1)


def test_too_many_corrections_altogether(conn, settings, session_id, monkeypatch):
    _limit(monkeypatch, corrections=1)
    corrections = [wrong(), wrong(category="word", quote="友達", better="同僚")]
    result, _ = _result(conn, settings, session_id, summary(corrections=corrections))
    assert _quotes(result) == ["駅に会う"]


def test_expressions_fit_the_role_of_the_learner(conn, settings, session_id, monkeypatch):
    _limit(monkeypatch, expressions=2)
    expressions = [
        useful(phrase="Check, please."),
        useful(phrase="お皿をください。", usage="Say this to pay."),
        useful(phrase="注文、お願いします"),  # said by the learner
        useful(phrase="ご注文は何になさいますか。", said_by="partner_role"),
        useful(),
        useful(phrase="お会計をお願いします"),
        useful(phrase="おすすめは何ですか。", said_by="both"),
        useful(phrase="お水をください。"),
    ]
    result, requests = _result(conn, settings, session_id, summary(expressions=expressions))
    assert [item["phrase"] for item in result["expressions"]] == ["お会計をお願いします。", "おすすめは何ですか。"]
    assert requests == 1


def test_messages_that_were_not_understood_are_left_out(conn, settings, session_id):
    messages.add_message(conn, session_id, "user", "ぬぽらげ")
    messages.add_message(conn, session_id, "assistant", NOT_UNDERSTOOD)
    llm = _llm(summary())
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert [line["text"] for line in json.loads(llm.calls[0][1][1]["content"])] == [
        ORDER,
        PARTNER_REPLY,
        MEET,
        PARTNER_REPLY,
    ]
    assert summaries.get_summary(conn, session_id)["is_partial"] is False


@pytest.mark.parametrize(("spare", "lines"), [(0, 2), (-1, 1), (len(PARTNER_REPLY), 3)])
def test_start_of_a_long_conversation_is_left_out(conn, settings, session_id, monkeypatch, spare, lines):
    monkeypatch.setattr(conversation_summary, "MAX_CHARACTERS", len(MEET + PARTNER_REPLY) + spare)
    llm = _llm(summary(corrections=[]))
    if lines == 1:  # only the partner is left
        with raises(NothingToSummarizeError, "conversation.nothing_to_summarize"):
            wrap_up(conn, Assistant(llm, settings), session_id)
        return
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert len(json.loads(llm.calls[0][1][1]["content"])) == lines
    assert summaries.get_summary(conn, session_id)["is_partial"] is True


def test_nothing_to_summarize(conn, settings):
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    llm = _llm()
    for _ in range(2):  # without messages, then without an understood one
        with raises(NothingToSummarizeError, "conversation.nothing_to_summarize"):
            wrap_up(conn, Assistant(llm, settings), session_id)
        messages.add_message(conn, session_id, "user", "Hello")
        messages.add_message(conn, session_id, "assistant", NOT_UNDERSTOOD)
    assert llm.calls == []


@pytest.mark.parametrize("change", ["turn", "deleted"])
def test_change_during_the_request(conn, settings, session_id, change):
    def answer():
        if change == "turn":
            messages.add_message(conn, session_id, "user", "はい")
        else:
            sessions.delete_session(conn, session_id)
        return summary()

    with raises(ConversationChangedError, "conversation.changed"):
        wrap_up(conn, Assistant(FakeLLMClient(responses={ConversationSummary: answer}), settings), session_id)
    assert summaries.get_summary(conn, session_id) is None


def _easy_summary(**values):
    """An answer for beginners. `values` replace fields of its expression."""
    expression = {
        **useful(phrase="おちゃをください。", usage="Say this to order tea.").model_dump(),
        "translation": "Tea, please.",
    }
    return TranslatedSummary(
        overview="You ordered ramen and used polite forms.",
        corrections=[wrong(explanation="Use 「で」 for the place where you meet.")],
        expressions=[TranslatedExpression(**(expression | values))],
    )


@pytest.mark.level("N5")
@pytest.mark.parametrize(
    "values", [{}, {"translation": ""}, {"translation": "おちゃ。"}, {"phrase": "御茶を頂戴致します。"}]
)
def test_summary_for_beginners(conn, settings, session_id, values):
    answers = iter([_easy_summary(**values), _easy_summary()])
    llm = FakeLLMClient(responses={TranslatedSummary: lambda: next(answers)})
    wrap_up(conn, Assistant(llm, settings), session_id)
    result = summaries.get_summary(conn, session_id)
    assert result["expressions"] == [
        {"phrase": "おちゃをください。", "usage": "Say this to order tea.", "translation": "Tea, please."}
    ]
    assert _quotes(result) == ["駅に会う"]
    assert len(llm.calls) == (2 if values else 1)


@pytest.mark.level("N5")
def test_expression_counts_more_than_its_translation(conn, settings, session_id):
    without = _easy_summary().model_copy(update={"expressions": []})
    answers = iter([_easy_summary(translation=""), without])
    llm = FakeLLMClient(responses={TranslatedSummary: lambda: next(answers)})
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert len(summaries.get_summary(conn, session_id)["expressions"]) == 1


@pytest.mark.level("N5")
def test_correction_counts_more_than_the_help(conn, settings, session_id):
    without = _easy_summary().model_copy(update={"corrections": []})
    answers = iter([_easy_summary(translation="", phrase="御茶を頂戴致します。"), without])
    llm = FakeLLMClient(responses={TranslatedSummary: lambda: next(answers)})
    wrap_up(conn, Assistant(llm, settings), session_id)
    assert _quotes(summaries.get_summary(conn, session_id)) == ["駅に会う"]


def test_only_misheard_messages(conn, settings, session_id):
    conn.execute("UPDATE messages SET is_misheard = 1 WHERE role = 'user'")
    llm = _llm(summary())
    with pytest.raises(NothingToSummarizeError):
        wrap_up(conn, Assistant(llm, settings), session_id)
    assert not llm.calls
