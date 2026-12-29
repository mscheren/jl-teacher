from contextlib import closing

import pytest

from jl_teacher.db import connect
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.repository import conversations, messages, sessions, summaries
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import NOT_UNDERSTOOD, ConversationClosedError, take_turn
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
