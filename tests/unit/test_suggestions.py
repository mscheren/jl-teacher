import json

import pytest

from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.suggestions import AnswerSuggestions
from jl_teacher.repository import conversations, messages, sessions, summaries
from jl_teacher.repository.messages import NOT_UNDERSTOOD
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import ConversationClosedError
from jl_teacher.services.suggestions import MAX_SENTENCE_LENGTH, NoSuggestionsError, suggest
from tests.errors import raises
from tests.fakes import SUGGESTED, SUMMARY_RESULT, FakeLLMClient, answer_suggestions

WISH = "One ramen, please"


@pytest.fixture
def session_id(conn) -> int:
    """A conversation in which the partner has asked something."""
    session_id = sessions.create_session(conn, Kind.CONVERSATION)
    conversations.set_situation(conn, session_id, "ラーメン屋で食事する", "客", "店員")
    messages.add_message(conn, session_id, "user", "すみません。")
    messages.add_message(conn, session_id, "assistant", "ご注文は？")
    return session_id


def _llm(*answers):
    """Answers in order."""
    remaining = iter(answers)
    return FakeLLMClient(responses={AnswerSuggestions: lambda: next(remaining)})


def _sentences(suggestions):
    return [item["sentence"] for item in suggestions]


def test_request_contains_conversation_situation_and_description(conn, settings, session_id):
    llm = _llm(answer_suggestions())
    result = suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)
    assert _sentences(result) == SUGGESTED
    assert all(item["note"] for item in result)
    system, request = llm.calls[0][1]
    assert "learner_role: 客" in system["content"]
    assert json.loads(request["content"]) == {
        "conversation": [{"speaker": "learner", "text": "すみません。"}, {"speaker": "partner", "text": "ご注文は？"}],
        "description": WISH,
    }


def test_before_the_first_message_there_is_no_situation(conn, settings):
    llm = _llm(answer_suggestions())
    suggest(conn, Assistant(llm, settings), None, "describe", WISH)
    system, request = llm.calls[0][1]
    assert "learner_role:" not in system["content"]
    assert json.loads(request["content"])["conversation"] == []


def test_lines_that_were_not_understood_are_left_out(conn, settings, session_id):
    messages.add_message(conn, session_id, "user", "One ramen")
    messages.add_message(conn, session_id, "assistant", NOT_UNDERSTOOD)
    llm = _llm(answer_suggestions())
    suggest(conn, Assistant(llm, settings), session_id, "not_understood", "")
    texts = [line["text"] for line in json.loads(llm.calls[0][1][1]["content"])["conversation"]]
    assert texts == ["すみません。", "ご注文は？"]


def test_nothing_to_ask_about(conn, settings):
    llm = _llm()
    with raises(NoSuggestionsError, "suggestion.nothing_said"):
        suggest(conn, Assistant(llm, settings), None, "not_understood", "")
    assert llm.calls == []


@pytest.mark.level("N5")
def test_sentences_with_unknown_kanji_are_requested_again(conn, settings, session_id):
    messages.add_message(conn, session_id, "user", "予約があります。")
    messages.add_message(conn, session_id, "assistant", "はい。")
    unreadable = answer_suggestions(
        "喫煙席をお願いします。", "禁煙席をお願いします。", "窓際がいいです。", note="Polite."
    )
    known = answer_suggestions("予約があります。", "はい、予約です。", note="Polite.")  # said before
    remaining = iter([unreadable, known])
    llm = FakeLLMClient({AnswerSuggestions: lambda: next(remaining)})
    result = suggest(conn, Assistant(llm, settings), session_id, "describe", "I have a reservation")
    assert _sentences(result) == ["予約があります。", "はい、予約です。"]
    assert "cannot read these Kanji" in llm.calls[1][1][-1]["content"]


@pytest.mark.level("N5")
def test_second_request_names_all_problems(conn, settings, session_id):
    llm = FakeLLMClient({AnswerSuggestions: lambda: answer_suggestions("喫煙席をお願いします。", note="Polite.")})
    suggest(conn, Assistant(llm, settings), session_id, "describe", "A seat")
    request = llm.calls[1][1][-1]["content"]
    assert "cannot read these Kanji" in request and "different sentences" in request


@pytest.mark.level("N5")
def test_more_sentences_count_more_than_unknown_kanji(conn, settings, session_id):
    unreadable = answer_suggestions(
        "喫煙席をお願いします。", "禁煙席をお願いします。", "窓際がいいです。", note="Polite."
    )
    remaining = iter([unreadable, answer_suggestions("はい。", note="Polite.")])
    llm = FakeLLMClient({AnswerSuggestions: lambda: next(remaining)})
    assert len(suggest(conn, Assistant(llm, settings), session_id, "describe", "A seat")) == 3


def test_every_kind_has_its_own_prompt_and_only_a_description_is_sent(conn, settings, session_id):
    prompts = set()
    for kind in ("describe", "ideas", "not_understood"):
        llm = _llm(answer_suggestions())
        suggest(conn, Assistant(llm, settings), session_id, kind, WISH)
        system, request = llm.calls[0][1]
        prompts.add(system["content"])
        assert (WISH in request["content"]) == (kind == "describe")
    assert len(prompts) == 3


def test_unusable_sentences_are_left_out(conn, settings, session_id):
    long = "あ" * (MAX_SENTENCE_LENGTH + 1)
    unusable = [
        "One ramen please",
        "",
        "はい。\nラーメンです。",
        long,
        "tanakaです。",
        "注文（ちゅうもん）です。",
        "客：はい。",
    ]
    repeated = SUGGESTED[0].replace("。", "！")
    llm = _llm(answer_suggestions(SUGGESTED[0], *unusable, repeated, SUGGESTED[1]))
    result = suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)
    assert _sentences(result) == SUGGESTED[:2]
    assert len(llm.calls) == 1


def test_no_more_sentences_than_wanted(conn, settings, session_id):
    llm = _llm(answer_suggestions(*SUGGESTED, "以上です。"))
    assert _sentences(suggest(conn, Assistant(llm, settings), session_id, "ideas", "")) == SUGGESTED


def test_note_in_another_language_is_left_out(conn, settings, session_id):
    llm = _llm(answer_suggestions(note="This is a polite way to say it."))
    result = suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)
    assert [item["note"] for item in result] == ["", "", ""]


def test_too_few_sentences_are_requested_again(conn, settings, session_id):
    llm = _llm(answer_suggestions(SUGGESTED[0]), answer_suggestions())
    assert _sentences(suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)) == SUGGESTED
    assert len(llm.calls) == 2


def test_one_sentence_is_enough_after_the_second_request(conn, settings, session_id):
    llm = _llm(answer_suggestions(SUGGESTED[0]), answer_suggestions("No"))
    assert _sentences(suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)) == SUGGESTED[:1]


def test_two_unusable_answers(conn, settings, session_id):
    llm = _llm(answer_suggestions("No"), answer_suggestions("No"))
    with raises(LLMError, "conversation.not_usable"):
        suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)


def test_description_without_an_intention(conn, settings, session_id):
    llm = _llm(answer_suggestions(understood=False))
    with raises(NoSuggestionsError, "suggestion.no_intention"):
        suggest(conn, Assistant(llm, settings), session_id, "describe", "asdf")
    assert len(llm.calls) == 1


def test_closed_conversation(conn, settings, session_id):
    last = messages.list_messages(conn, session_id)[-1]["id"]
    summaries.add_summary(conn, session_id, SUMMARY_RESULT, last)
    llm = _llm()
    with raises(ConversationClosedError, "conversation.closed"):
        suggest(conn, Assistant(llm, settings), session_id, "describe", WISH)
    assert llm.calls == []
