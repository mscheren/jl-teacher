from contextlib import closing
from dataclasses import replace

import pytest

from jl_teacher.db import connect
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.conversation import ConversationTurn, ParaphrasedTurn, TranslatedTurn
from jl_teacher.repository import conversations, messages, sessions, summaries
from jl_teacher.repository.messages import NOT_UNDERSTOOD
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import ConversationClosedError, take_turn
from jl_teacher.settings_store import LearnerSettings
from tests.errors import raises
from tests.fakes import ASKED, PARTNER_REPLY, SUMMARY_RESULT, FakeLLMClient, conversation_turn

SITUATION = {"scenario": "ラーメン屋で食事する", "learner_role": "客", "partner_role": "店員"}


@pytest.fixture
def session_id(conn) -> int:
    return sessions.create_session(conn, Kind.CONVERSATION)


def _llm(*turns):
    """Answers with the given turns in order."""
    remaining = iter(turns)
    return FakeLLMClient(responses={ConversationTurn: lambda: next(remaining)})


def _contents(conn, session_id):
    return [(message["role"], message["content"]) for message in messages.list_messages(conn, session_id)]


def _name(conn, session_id):
    return sessions.get_session(conn, session_id)["name"]


def test_first_turn_sets_situation_and_name(conn, settings, session_id):
    llm = _llm(conversation_turn(reply=f" {PARTNER_REPLY}\n"))
    take_turn(conn, Assistant(llm, settings), session_id, "注文お願いします。")
    assert _contents(conn, session_id) == [("user", "注文お願いします。"), ("assistant", PARTNER_REPLY)]
    assert conversations.get_situation(conn, session_id) == SITUATION
    assert _name(conn, session_id) == SITUATION["scenario"]
    system, user = llm.calls[0][1]
    assert "starts with the learner's first message" in system["content"]
    assert user == {"role": "user", "content": "注文お願いします。"}


def test_later_turns_contain_situation_and_history(conn, settings, session_id):
    llm = _llm(
        conversation_turn(), conversation_turn(scenario="駅で道を聞く", learner_role="旅行者", partner_role="駅員")
    )
    take_turn(conn, Assistant(llm, settings), session_id, "注文お願いします。")
    take_turn(conn, Assistant(llm, settings), session_id, "駅はどこですか。")
    system, *history = llm.calls[1][1]
    assert "Current situation: ラーメン屋で食事する. The learner plays 客, you play 店員." in system["content"]
    assert [message["content"] for message in history] == ["注文お願いします。", PARTNER_REPLY, "駅はどこですか。"]
    assert conversations.get_situation(conn, session_id)["partner_role"] == "駅員"
    assert _name(conn, session_id) == SITUATION["scenario"]  # the name stays


def test_help_is_stored_with_the_message_of_the_learner(conn, settings, session_id):
    take_turn(conn, Assistant(_llm(conversation_turn()), settings), session_id, "注文お願いします。", ASKED)
    said, answer = messages.list_messages(conn, session_id)
    assert said["help"] == {"asked": ASKED}
    assert "asked" not in (answer["help"] or {})


def test_name_chosen_by_the_user_is_kept(conn, settings, session_id):
    sessions.rename_session(conn, session_id, "練習")
    take_turn(conn, Assistant(_llm(conversation_turn()), settings), session_id, "注文お願いします。")
    assert _name(conn, session_id) == "練習"


@pytest.mark.parametrize("text", ["Can you speak English?", "Wo ist der Bahnhof?", "123"])
def test_other_languages_are_not_understood_without_a_request(conn, settings, session_id, text):
    llm = _llm()
    take_turn(conn, Assistant(llm, settings), session_id, text)
    assert _contents(conn, session_id) == [("user", text), ("assistant", NOT_UNDERSTOOD)]
    assert conversations.get_situation(conn, session_id) is None
    assert _name(conn, session_id) == ""
    assert llm.calls == []


def test_message_that_makes_no_sense_keeps_the_situation(conn, settings, session_id):
    empty = conversation_turn(understood=False, scenario="", learner_role="", partner_role="", reply="")
    take_turn(conn, Assistant(_llm(conversation_turn()), settings), session_id, "注文お願いします。")
    take_turn(conn, Assistant(_llm(empty), settings), session_id, "今天天气很好")
    assert _contents(conn, session_id)[-1] == ("assistant", NOT_UNDERSTOOD)
    assert conversations.get_situation(conn, session_id) == SITUATION


UNUSABLE = [
    conversation_turn(reply="What would you like to order?"),
    conversation_turn(reply=""),
    conversation_turn(scenario="Ordering in a restaurant"),
    conversation_turn(partner_role=""),
]


@pytest.mark.parametrize("turn", UNUSABLE)
def test_unusable_answer_is_requested_again(conn, settings, session_id, turn):
    llm = _llm(turn, conversation_turn())
    take_turn(conn, Assistant(llm, settings), session_id, "注文お願いします。")
    assert _contents(conn, session_id)[-1] == ("assistant", PARTNER_REPLY)
    assert len(llm.calls) == 2


@pytest.mark.parametrize("turn", UNUSABLE)
def test_two_unusable_answers_store_nothing(conn, settings, session_id, turn):
    with raises(LLMError, "conversation.not_usable"):
        take_turn(conn, Assistant(_llm(turn, turn), settings), session_id, "注文お願いします。")
    assert _contents(conn, session_id) == []


def test_conversation_is_closed_directly_before_the_turn_is_stored(conn, settings, session_id, monkeypatch):
    take_turn(conn, Assistant(_llm(conversation_turn()), settings), session_id, "注文お願いします。")
    conn.commit()
    last = messages.list_messages(conn, session_id)[-1]["id"]
    add_message = messages.add_message

    def close_first(*args):
        with closing(connect(settings.db_path)) as other:
            summaries.add_summary(other, session_id, SUMMARY_RESULT, last)
            other.commit()
        return add_message(*args)

    monkeypatch.setattr(messages, "add_message", close_first)
    with raises(ConversationClosedError, "conversation.closed"):
        take_turn(conn, Assistant(_llm(conversation_turn()), settings), session_id, "はい。")


EASY = "おちゃですか、みずですか。"


def _translated_turn(**values):
    fields = {**conversation_turn(reply=EASY).model_dump(), "replies": ["みずをください。"], "how_to_say": ""}
    return TranslatedTurn(**(fields | {"translation": "Tea or water?"} | values))


def _help(conn, settings, session_id, schema, *turns, text="こんにちは。"):
    """The help for the answer and the number of requests."""
    remaining = iter(turns)
    llm = FakeLLMClient(responses={schema: lambda: next(remaining)})
    take_turn(conn, Assistant(llm, settings), session_id, text)
    return messages.list_messages(conn, session_id)[-1]["help"], len(llm.calls)


@pytest.mark.level("N5")
def test_help_for_beginners(conn, settings, session_id):
    turn = _translated_turn(replies=[" みずをください。", "Tea, please."])
    found = _help(conn, settings, session_id, TranslatedTurn, turn)
    assert found == ({"translation": "Tea or water?", "replies": ["みずをください。"]}, 1)


@pytest.mark.level("N5")
def test_message_in_another_language_is_answered_with_how_to_say_it(conn, settings, session_id):
    turn = _translated_turn(understood=False, scenario="", reply="", how_to_say="みずをください。")
    found = _help(conn, settings, session_id, TranslatedTurn, turn, text="Water, please")
    assert found == ({"how_to_say": "みずをください。"}, 1)
    assert _contents(conn, session_id)[-1] == ("assistant", NOT_UNDERSTOOD)
    assert conversations.get_situation(conn, session_id) is None


@pytest.mark.level("N5")
@pytest.mark.parametrize("values", [{"reply": "御飯は如何ですか。"}, {"translation": "おちゃですか。"}])
def test_answer_that_does_not_fit_the_level_is_requested_again(conn, settings, session_id, values):
    _, requests = _help(conn, settings, session_id, TranslatedTurn, _translated_turn(**values), _translated_turn())
    assert _contents(conn, session_id)[-1] == ("assistant", EASY)
    assert requests == 2


@pytest.mark.level("N5")
def test_message_in_another_language_is_never_understood(conn, settings, session_id):
    turn = _translated_turn(how_to_say="みずをください。")
    found = _help(conn, settings, session_id, TranslatedTurn, turn, text="Water, please")
    assert found == ({"how_to_say": "みずをください。"}, 1)
    assert _contents(conn, session_id)[-1] == ("assistant", NOT_UNDERSTOOD)


@pytest.mark.level("N5")
@pytest.mark.parametrize("how_to_say", ["", "御飯を御願い致します。"])
def test_how_to_say_it_has_to_be_readable(conn, settings, session_id, how_to_say):
    turns = [_translated_turn(understood=False, how_to_say=text) for text in (how_to_say, "みずをください。")]
    found = _help(conn, settings, session_id, TranslatedTurn, *turns, text="Water, please")
    assert found == ({"how_to_say": "みずをください。"}, 2)


@pytest.mark.level("N5")
def test_chinese_is_no_way_to_say_it(conn, settings, session_id):
    turns = [_translated_turn(understood=False, how_to_say=text) for text in ("请给我水。", "", "みずをください。")]
    for first in turns[:2]:
        found = _help(conn, settings, session_id, TranslatedTurn, first, turns[2], text="我想喝咖啡")
        assert found == ({"how_to_say": "みずをください。"}, 2)


def test_message_with_a_mistyped_character_is_answered(conn, settings, session_id):
    take_turn(conn, Assistant(FakeLLMClient(), settings), session_id, "明日の时间は何时ですか。")
    assert conversations.get_situation(conn, session_id)


@pytest.mark.level("N4")
def test_keywords_can_consist_of_kanji(conn, settings, session_id):
    found, _ = _help(conn, settings, session_id, TranslatedTurn, _translated_turn(replies=["明日", "九時"]))
    assert found["replies"] == ["明日", "九時"]


@pytest.mark.level("N5")
def test_usable_answer_is_not_replaced_by_one_without_a_reply(conn, settings, session_id):
    turns = _translated_turn(translation=""), _translated_turn(understood=False)
    found, _ = _help(conn, settings, session_id, TranslatedTurn, *turns)
    assert found == {"replies": ["みずをください。"]}


@pytest.mark.level("N5")
def test_kanji_of_the_name_can_be_used(conn, settings, session_id):
    settings = replace(settings, learner=LearnerSettings(name="渡邊"))
    assert (
        _help(conn, settings, session_id, TranslatedTurn, _translated_turn(reply="渡邊さん、おげんきですか。"))[1] == 1
    )


@pytest.mark.level("N5")
def test_kanji_of_the_learner_can_be_used(conn, settings, session_id):
    turn = _translated_turn(reply="御飯ですか。")
    assert _help(conn, settings, session_id, TranslatedTurn, turn, text="御飯をください。")[1] == 1


@pytest.mark.level("N3")
def test_paraphrase(conn, settings, session_id):
    turn = ParaphrasedTurn(**conversation_turn().model_dump(), paraphrase="はい、何を食べますか。")
    assert _help(conn, settings, session_id, ParaphrasedTurn, turn) == ({"paraphrase": "はい、何を食べますか。"}, 1)
