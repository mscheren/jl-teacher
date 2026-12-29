import json

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.correction import Correction, Edit, TranslatedCorrection
from jl_teacher.repository import corrections, sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.correction import (
    NOT_JAPANESE,
    NotJapaneseError,
    correct_text,
    set_session_correction,
)
from tests.errors import raises
from tests.fakes import LEARNER_TEXT, FakeLLMClient, clean_correction, correction, not_japanese


def _llm(*answers):
    """Answers with the given corrections in order. An exception is raised."""
    remaining = iter(answers)

    def respond():
        answer = next(remaining)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return FakeLLMClient(responses={Correction: respond})


def _kinds(result):
    return [segment["kind"] for segment in result["segments"]]


def _changed(**values):
    return correction().model_copy(update=values)


def test_correction_with_errors(settings):
    llm = _llm(correction())
    result = correct_text(Assistant(llm, settings), LEARNER_TEXT)
    assert _kinds(result) == ["correct", "error", "error", "correct", "suggestion", "correct"]
    assert result["summary"] == "助詞と動詞の形を直しました。"
    assert llm.calls[0][1][1] == {"role": "user", "content": LEARNER_TEXT}


def test_text_without_errors(settings):
    result = correct_text(Assistant(_llm(clean_correction("はい、そうです。")), settings), "はい、そうです。")
    assert result["segments"] == [{"kind": "correct", "text": "はい、そうです。"}]
    assert result["summary"] == ""


def test_text_with_suggestions_only(settings):
    answer = Correction(
        is_japanese=True,
        intended_meaning="犬を飼っています。",
        corrected_text="犬を飼っています。",
        edits=[Edit(original="持って", corrected="飼って", kind="suggestion", explanation="動物には「飼う」です。")],
        summary="「飼う」が自然です。",
    )
    assert correct_text(Assistant(_llm(answer), settings), "犬を持っています。")["summary"] == "「飼う」が自然です。"


def test_edits_without_change_are_ignored(settings):
    edit = Edit(original="はい", corrected="はい", kind="error", explanation="")
    answer = clean_correction("はい。").model_copy(update={"edits": [edit], "summary": "直しました。"})
    result = correct_text(Assistant(_llm(answer), settings), "はい。")
    assert (_kinds(result), result["summary"]) == (["correct"], "")


@pytest.mark.parametrize("text", ["Hello, how are you?", "watashi wa gakusei desu", "12345"])
def test_text_without_japanese_characters_is_rejected_without_a_request(settings, text):
    llm = _llm()
    with pytest.raises(NotJapaneseError, match=str(NOT_JAPANESE)):
        correct_text(Assistant(llm, settings), text)
    assert llm.calls == []


def test_text_rejected_by_the_model(settings):
    with pytest.raises(NotJapaneseError):
        correct_text(Assistant(_llm(not_japanese()), settings), "今天天气很好")


UNUSABLE = [
    _changed(edits=[Edit(original="駅", corrected="駅に", kind="error", explanation="「に」が必要です。")]),
    _changed(
        edits=[
            *correction().edits[:2],
            correction().edits[2].model_copy(update={"explanation": "Use 飼う for animals and pets."}),
        ]
    ),
    _changed(summary=""),
    _changed(summary="Two errors were corrected."),
    _changed(edits=[]),  # corrected_text differs from the text, but the changes are missing
]


@pytest.mark.parametrize("answer", UNUSABLE)
def test_unusable_answer_is_requested_again_with_the_reason(settings, answer):
    llm = _llm(answer, correction())
    assert "error" in _kinds(correct_text(Assistant(llm, settings), LEARNER_TEXT))
    retry = llm.calls[1][1]
    assert [message["role"] for message in retry] == ["system", "user", "assistant", "user"]
    assert json.loads(retry[2]["content"])["corrected_text"] == answer.corrected_text
    assert "cannot be used" in retry[3]["content"]


@pytest.mark.parametrize("answer", UNUSABLE)
def test_two_unusable_answers_are_an_error(settings, answer):
    with raises(LLMError, "correction.not_usable"):
        correct_text(Assistant(_llm(answer, answer), settings), LEARNER_TEXT)


SUPERFLUOUS = Edit(original="昨日", corrected="昨日学校", kind="error", explanation="「学校」が必要です。")
CONTRADICTORY = _changed(edits=[SUPERFLUOUS, *correction().edits], summary="一回目です。")
FURTHER_CHANGES = _changed(corrected_text="違います。", summary="確認できません。")


@pytest.mark.parametrize(
    ("first", "second", "summary"),
    [
        (CONTRADICTORY, correction(), "助詞と動詞の形を直しました。"),
        (CONTRADICTORY, CONTRADICTORY.model_copy(update={"summary": "二回目です。"}), "二回目です。"),
        (CONTRADICTORY, FURTHER_CHANGES, "一回目です。"),
        (CONTRADICTORY, UNUSABLE[0], "一回目です。"),
        (CONTRADICTORY, not_japanese(), "一回目です。"),
        (CONTRADICTORY, LLMError(Text("model.unavailable", provider="Example")), "一回目です。"),
        (FURTHER_CHANGES, CONTRADICTORY, "一回目です。"),
        (FURTHER_CHANGES, UNUSABLE[2], "確認できません。"),
    ],
)
def test_the_more_reliable_of_two_answers_is_used(settings, first, second, summary):
    llm = _llm(first, second)
    result = correct_text(Assistant(llm, settings), LEARNER_TEXT)
    assert result["summary"] == summary
    assert _kinds(result).count("error") == 2  # the superfluous edit is never shown
    assert len(llm.calls) == 2


def test_superfluous_edit_of_a_correct_text_is_not_shown(settings):
    edit = Edit(original="写真", corrected="写真を", kind="error", explanation="助詞が必要です。")
    answer = clean_correction("写真を撮ります。").model_copy(update={"edits": [edit], "summary": "助詞を直しました。"})
    llm = _llm(answer, answer)
    result = correct_text(Assistant(llm, settings), "写真を撮ります。")
    assert result["segments"] == [{"kind": "correct", "text": "写真を撮ります。"}]
    assert result["summary"] == ""
    assert len(llm.calls) == 2


def test_failed_second_request_is_an_error_without_a_usable_answer(settings):
    with raises(LLMError, "model.unavailable"):
        correct_text(
            Assistant(_llm(UNUSABLE[0], LLMError(Text("model.unavailable", provider="Example"))), settings),
            LEARNER_TEXT,
        )


def test_set_session_correction_stores_and_names(conn, settings):
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    assert set_session_correction(conn, Assistant(_llm(correction()), settings), session_id, LEARNER_TEXT)
    stored = corrections.get_correction(conn, session_id)
    assert stored is not None
    assert stored["text"] == LEARNER_TEXT
    assert "error" in _kinds(stored["result"])
    assert sessions.get_session(conn, session_id)["name"] == "昨日学校行かないでした。 犬を持っています。"


def test_only_the_first_text_of_a_session_is_stored(conn, settings):
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    assert set_session_correction(conn, Assistant(_llm(correction()), settings), session_id, LEARNER_TEXT)
    assert not set_session_correction(conn, Assistant(_llm(clean_correction("はい")), settings), session_id, "はい")
    assert corrections.get_correction(conn, session_id)["text"] == LEARNER_TEXT


def test_correction_is_deleted_with_its_session(conn, settings):
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, Assistant(_llm(correction()), settings), session_id, LEARNER_TEXT)
    sessions.delete_session(conn, session_id)
    assert corrections.get_correction(conn, session_id) is None


def _translated(translation="I did not go to school yesterday. I have a dog.", **values):
    edits = [
        edit.model_copy(update={"explanation": "Use に for the place that you go to."}) for edit in correction().edits
    ]
    fields = {**correction().model_dump(), "edits": edits, "summary": "You use polite forms well.", **values}
    return TranslatedCorrection(**fields, translation=translation)


def _requested(settings, *answers):
    remaining = iter(answers)
    llm = FakeLLMClient(responses={TranslatedCorrection: lambda: next(remaining)})
    return correct_text(Assistant(llm, settings), LEARNER_TEXT), len(llm.calls)


@pytest.mark.level("N5")
def test_translation_in_the_language_of_the_interface(settings):
    result, requests = _requested(settings, _translated())
    assert result["translation"] == "I did not go to school yesterday. I have a dog."
    assert requests == 1


@pytest.mark.level("N5")
@pytest.mark.parametrize("translation", ["", "昨日は学校に行きませんでした。犬を飼っています。", "犬がいます。"])
def test_correction_is_used_without_a_usable_translation(settings, translation):
    result, requests = _requested(settings, *[_translated(translation)] * 2)
    assert "translation" not in result
    assert requests == 2


@pytest.mark.level("N5")
def test_japanese_explanations_are_not_used_at_a_level_that_cannot_read_them(settings):
    answer = _translated(summary="助詞の使い方と動詞の過去の形を直しました。とてもよく書けています。")
    with raises(LLMError, "correction.not_usable"):
        _requested(settings, answer, answer)


@pytest.mark.level("N5")
def test_explanation_can_quote_a_japanese_example(settings):
    summary = "Say 「行きませんでした」 for the past. Example: 「きのう、学校に行きませんでした。」"
    assert _requested(settings, _translated(summary=summary)) == (
        {**_requested(settings, _translated())[0], "summary": summary},
        1,
    )


@pytest.mark.level("N3")
def test_answer_that_the_learner_can_read_is_preferred(settings):
    hard = _changed(summary="述語の活用と助詞の欠落を是正し、推敲しました。")
    results = [
        correct_text(Assistant(_llm(*answers), settings), LEARNER_TEXT)["summary"]
        for answers in ([hard, correction()], [hard, _changed(summary="")])
    ]
    assert results == [correction().summary, hard.summary]
