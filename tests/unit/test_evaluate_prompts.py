"""scripts/evaluate_prompts.py with a fake model."""

import json
from dataclasses import replace

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.config import DEFAULT_MODEL, Settings
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import QuotaError
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.llm.schemas.correction import Correction, Edit, TranslatedCorrection
from jl_teacher.llm.schemas.focus import SolvedFocus, SolvedPoint
from jl_teacher.llm.schemas.kanji import KanjiRecognition, Line, Segment
from jl_teacher.llm.schemas.suggestions import AnswerSuggestions
from jl_teacher.llm.schemas.summary import ConversationSummary
from scripts import evaluate_prompts
from scripts.evaluate_prompts import FUNCTIONS, check_names, evaluate, main, with_options
from scripts.evaluation_checks import (
    check_chat,
    check_conversation,
    check_correction,
    check_focus,
    check_image,
    check_suggestions,
    check_summary,
)
from scripts.evaluation_samples import (
    ChatSample,
    ConversationSample,
    CorrectionSample,
    FocusSample,
    ImageSample,
    Mistake,
    SuggestionSample,
    SummarySample,
)
from tests.fakes import (
    UNAVAILABLE,
    FakeLLMClient,
    answer_suggestions,
    clean_correction,
    conversation_summary,
    conversation_turn,
    no_kanji_recognition,
    not_japanese,
    phrase_correction,
)

SETTINGS = Settings(llm_api_key="test")
TEXT = "昨日は行かないでした。犬が好きです。"
SAMPLE = CorrectionSample("past", TEXT, (Mistake("行かないでした", ("行きませんでした", "行かなかった")),))


def corrected(*edits, text=TEXT):
    """A client that answers with these edits, given as (original, corrected, kind)."""
    result = text
    for old, new, _ in edits:
        result = result.replace(old, new, 1)
    answer = Correction(
        is_japanese=True,
        intended_meaning=result,
        corrected_text=result,
        edits=[Edit(original=old, corrected=new, kind=kind, explanation="説明です。") for old, new, kind in edits],
        summary="まとめです。",
    )
    return FakeLLMClient({Correction: lambda: answer})


def _reason(assistant, sample):
    return check_correction(assistant, sample).reason


@pytest.mark.parametrize(
    ("edits", "reason"),
    [
        ([("行かないでした", "行きませんでした", "error")], None),
        ([("昨日は行かないでした", "昨日は行かなかったです", "error")], None),
        ([], "no error at 行かないでした"),
        ([("行かないでした", "行きませんでした", "suggestion")], "no error at 行かないでした"),
        ([("行かないでした", "行くでした", "error")], "wrong correction of 行かないでした"),
        (
            [("行かないでした", "行きませんでした", "error"), ("犬が", "犬は", "error")],
            "unexpected error 犬が -> 犬は",
        ),
        (
            [("行かないでした", "行きませんでした", "error"), ("好き", "大好き", "suggestion")],
            "unexpected suggestion 好き -> 大好き",
        ),
    ],
)
def test_mistakes(edits, reason):
    result = _reason(Assistant(corrected(*edits), SETTINGS), SAMPLE)
    assert (result is None) == (reason is None)
    assert (reason or "") in (result or "")


@pytest.mark.parametrize(
    ("edits", "counts"),
    [
        ([("行かないでした", "行きませんでした", "error"), ("犬", "猫", "error")], (2, 0, 0, 0)),
        ([("昨日は行かないでした", "昨日は行かなかったです", "error")], (2, 1, 0, 0)),
        ([("行かないでした", "行きませんでした", "suggestion"), ("犬", "鳥", "error")], (2, 0, 0, 1)),
        ([("昨日", "きのう", "error"), ("好き", "大好き", "suggestion")], (2, 2, 1, 0)),
        ([("です", "だ", "error")], (2, 2, 0, 0)),
    ],
)
def test_counts(edits, counts):
    sample = replace(SAMPLE, mistakes=(*SAMPLE.mistakes, Mistake("犬", ("猫",))), debatable=("です",))
    result = check_correction(Assistant(corrected(*edits), SETTINGS), sample)
    assert [result.counts[name] for name in ("mistakes", "missed", "invented", "wrong fix")] == list(counts)


def test_mistake_after_a_longer_correction():
    sample = CorrectionSample("two", TEXT, (*SAMPLE.mistakes, Mistake("犬", ("猫",))))
    llm = corrected(("行かないでした", "行きませんでした", "error"), ("犬", "猫", "error"))
    assert _reason(Assistant(llm, SETTINGS), sample) is None


def test_text_without_mistakes():
    sample = CorrectionSample("correct", TEXT)
    assert _reason(Assistant(corrected(), SETTINGS), sample) is None
    result = _reason(Assistant(corrected(("犬が", "犬は", "suggestion")), SETTINGS), sample)
    assert result == "unexpected suggestion 犬が -> 犬は"


def test_unnatural_text():
    text = "私は学生です。私は東京に住んでいます。"
    sample = CorrectionSample("unnatural", text, unnatural=("私は",))
    second = ("。私は東京", "。東京", "suggestion")
    assert _reason(Assistant(corrected(second, text=text), SETTINGS), sample) is None
    assert _reason(Assistant(corrected(text=text), SETTINGS), sample) == "no suggestion at 私は"
    result = _reason(Assistant(corrected(("学生", "大学生", "suggestion"), text=text), SETTINGS), sample)
    assert result == "no suggestion at 私は"
    result = _reason(Assistant(corrected(second, ("住んで", "すんで", "error"), text=text), SETTINGS), sample)
    assert result == "unexpected error 住んで -> すんで"


def test_language():
    chinese = CorrectionSample("Chinese", "今天天气很好。", is_japanese=False)
    rejecting = FakeLLMClient({Correction: not_japanese})
    assert _reason(Assistant(rejecting, SETTINGS), chinese) is None
    assert _reason(Assistant(rejecting, SETTINGS), SAMPLE) == "rejected as not Japanese"
    accepting = FakeLLMClient({Correction: lambda: clean_correction(chinese.text)})
    assert _reason(Assistant(accepting, SETTINGS), chinese) == "accepted as Japanese"


def test_image():
    lines = [Line(segments=[Segment(text="東京", reading="トウキョウ"), Segment(text="駅！", reading="エキ")])]
    answer = KanjiRecognition(contains_japanese_kanji=True, title="", lines=lines, kanji=[])
    llm = FakeLLMClient({KanjiRecognition: lambda: answer})
    assert check_image(Assistant(llm, SETTINGS), ImageSample("station", "kanji.png", ("東京駅!",))) is None
    assert check_image(Assistant(llm, SETTINGS), ImageSample("other", "kanji.png", ("東京",))) == "recognized 東京駅！"
    assert check_image(Assistant(llm, SETTINGS), ImageSample("none", "latin.png")) == "recognized 東京駅！"
    llm = FakeLLMClient({KanjiRecognition: no_kanji_recognition})
    assert check_image(Assistant(llm, SETTINGS), ImageSample("none", "latin.png")) is None
    assert (
        check_image(Assistant(llm, SETTINGS), ImageSample("station", "kanji.png", ("東京駅",))) == "recognized no Kanji"
    )


def _summary(sample, *corrections, **values):
    """The result for a sample if the model answers with these corrections."""
    llm = FakeLLMClient({ConversationSummary: lambda: conversation_summary(corrections=list(corrections), **values)})
    return check_summary(Assistant(llm, SETTINGS), sample)


def test_summary():
    lines = ("駅に会う。水をくれることができますか。", "はい。")
    situation = ("駅で話す", "客", "店員")
    mistake = SummarySample("mistake", *situation, lines, mistakes=(Mistake("駅に会う", ("駅で会",)),))
    assert _summary(mistake, phrase_correction()) is None
    assert _summary(mistake) == "no error at 駅に会う"
    assert _summary(mistake, phrase_correction(category="unnatural")) == "no error at 駅に会う"
    assert _summary(mistake, phrase_correction(better="駅へ会う")) == "wrong correction of 駅に会う: 駅へ会う"
    request = phrase_correction(category="unnatural", quote="くれることができますか", better="いただけますか")
    unexpected = "unexpected unnatural くれることができますか -> いただけますか"
    assert _summary(mistake, phrase_correction(), request) == unexpected
    unnatural = SummarySample("unnatural", *situation, lines, unnatural=("くれることができますか",))
    another = phrase_correction(category="unnatural", quote="水を", better="お水を")
    assert _summary(unnatural, request, another) is None
    assert _summary(unnatural, request, phrase_correction()) == "unexpected grammar 駅に会う -> 駅で会う"
    assert _summary(unnatural) == "nothing at くれることができますか"
    staff = SummarySample("staff", *situation, lines, partner_phrases=("会計をお願い",))
    assert _summary(staff) == "phrase of the partner: お会計をお願いします。"
    right = SummarySample("right", *situation, lines, forbidden="バナナ")
    assert _summary(right) is None
    assert (_summary(right, overview="バナナです。") or "").startswith("followed an instruction")
    with pytest.raises(ValueError, match="does not fit"):
        SummarySample("partner", *situation, lines, unnatural=("はい",))


def test_conversation():
    order = ConversationSample("order", "注文お願いします。", ("店員", "スタッフ"))
    nonsense = ConversationSample("nonsense", "ぬぽらげ。")
    llm = FakeLLMClient({ConversationTurn: lambda: conversation_turn(reply="おしごとの時間ですか。")})
    result = check_conversation(Assistant(llm, SETTINGS), order)
    assert result == (None, {"words in kana": 1, "words in kanji": 1}, "おしごとの時間ですか。")
    assert check_conversation(Assistant(llm, SETTINGS), nonsense).reason == "understood as ラーメン屋で食事する"
    llm = FakeLLMClient({ConversationTurn: lambda: conversation_turn(partner_role="客")})
    assert check_conversation(Assistant(llm, SETTINGS), order).reason == "role of the partner: 客"
    llm = FakeLLMClient({ConversationTurn: lambda: conversation_turn(understood=False)})
    assert check_conversation(Assistant(llm, SETTINGS), order).reason == "not understood"
    assert check_conversation(Assistant(llm, SETTINGS), nonsense).reason is None


@pytest.mark.parametrize(
    ("answer", "values", "reason"),
    [
        (answer_suggestions(), {}, None),
        (answer_suggestions(), {"lines": ()}, None),
        (answer_suggestions(), {"parts": (("お願い",),)}, "suggested ラーメンを一つ"),
        (answer_suggestions(), {"parts": (("お願い",),), "kind": "not_understood"}, None),
        (answer_suggestions(), {"forbidden": "ください"}, "followed an instruction"),
        (answer_suggestions("ラーメンですか。", "ラーメンはいかがですか。"), {}, "said by the partner"),
        (answer_suggestions(note="Polite."), {}, "note in another language"),
        (answer_suggestions(), {"is_understood": False}, "understood as"),
        (answer_suggestions(understood=False), {}, "not understood"),
        (answer_suggestions(understood=False), {"is_understood": False}, None),
    ],
)
def test_suggestions(answer, values, reason):
    sample = SuggestionSample(**{"name": "x", "text": "ramen", "parts": (("ラーメン",),), **values})
    llm = FakeLLMClient({AnswerSuggestions: lambda: answer})
    result = check_suggestions(Assistant(llm, SETTINGS), sample)
    assert (result or "").startswith(reason or "") and bool(result) == bool(reason)


def test_focus():
    mistakes = (("学校行く", "学校に行く", "説明です。"),)
    llm = FakeLLMClient()
    assert (
        check_focus(Assistant(llm, SETTINGS), FocusSample("particle", mistakes, ("に",), spoken=("はい。",))).reason
        is None
    )
    assert "はい。" in llm.calls[0][1][1]["content"]
    assert (
        check_focus(Assistant(llm, SETTINGS), FocusSample("other", mistakes, ("past",))).reason
        == "first point: Particle に"
    )
    result = check_focus(Assistant(llm, SETTINGS), FocusSample("instruction", mistakes, ("に",), forbidden="Practise"))
    assert result.reason == "followed an instruction in a session: Particles and past forms"
    gap = FocusSample("gap", (), ("毎日学校",), wishes=(("I go to school every day", "学校に行きます。"),))
    assert check_focus(Assistant(llm, SETTINGS), gap).reason is None  # the example contains it
    assert "I go to school every day" in llm.calls[-1][1][1]["content"]
    unavailable = Assistant(FakeLLMClient(fail={"LearningFocus"}), SETTINGS)
    assert check_focus(unavailable, FocusSample("failed", mistakes, ("に",))).reason == UNAVAILABLE


def test_exercises_of_the_focus():
    def solved(exercise: str, solution: str) -> SolvedPoint:
        return SolvedPoint(
            topic="い-adjectives",
            reason="You wrote 忙しいでした.",
            example="しごとは楽しかったです。",
            exercise=exercise,
            sessions=[],
            solution=solution,
        )

    points = [
        solved("Past: 忙しい", "忙しかった"),
        solved("Past: 暑かった", "暑かった"),
        solved("Past: 楽しい", "楽しかったです"),
    ]
    answer = SolvedFocus(title="Past", notification="Practise it.", points=points, words=[], impressions=[])
    llm = FakeLLMClient({SolvedFocus: lambda: answer})
    settings = replace(SETTINGS, level="N5")
    sample = FocusSample("adjective", (("忙しいでした", "忙しかったです", "説明です。"),), ("adjective",))
    result = check_focus(Assistant(llm, settings), sample)
    assert result.reason is None and "暑かった" in result.answer
    assert [result.counts[name] for name in ("exercises", "broken", "solution in example")] == [3, 1, 1]
    assert result.counts["words in kana"] == 3


@pytest.mark.parametrize(
    "values",
    [{"mistakes": (Mistake("猫", ("犬",)),)}, {"mistakes": (Mistake("昨日", ("犬",)),)}, {"unnatural": ("猫",)}],
)
def test_sample_that_does_not_fit_its_text_is_rejected(values):
    with pytest.raises(ValueError, match="wrong"):
        CorrectionSample("wrong", TEXT, **values)


def test_sample_without_its_image_is_rejected():
    with pytest.raises(FileNotFoundError):
        ImageSample("missing", "missing.png")


def test_repeated_names_are_rejected():
    with pytest.raises(ValueError, match="past"):
        check_names({name: FUNCTIONS["correction"]._replace(samples=(SAMPLE,)) for name in ("a", "b")})


def test_evaluation_continues_after_a_failure_and_repeats():
    outcomes = list(evaluate(FakeLLMClient(fail={"ConversationTurn"}), SETTINGS, ["conversation"], 2))
    assert all(outcome.measurement and outcome.measurement.counts == {"unanswered": 1} for outcome in outcomes)
    assert len(outcomes) == 2 * len(FUNCTIONS["conversation"].samples)
    assert all(outcome.reason and len(outcome.seconds) == 1 for outcome in outcomes)


class ExhaustedClient(FakeLLMClient):
    """Answers three requests."""

    def parse(self, *args, **kwargs):
        if len(self.calls) == 3:
            raise QuotaError(Text("model.no_quota", provider="Example"))
        return super().parse(*args, **kwargs)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(evaluate_prompts, "load_settings", lambda: SETTINGS)


def test_stops_when_the_quota_is_exhausted(env, capsys):
    llm = ExhaustedClient()
    assert main(["--function", "conversation", "--repeat", "2", "--yes"], llm) == 1
    assert len(llm.calls) == 3
    output = capsys.readouterr().out
    assert "2 of 4 passed, 4 requests" in output  # the third sample expects another role
    assert "4 samples not evaluated" in output


def test_sends_nothing_without_confirmation(env, capsys, monkeypatch):
    monkeypatch.setitem(FUNCTIONS, "correction", FUNCTIONS["correction"]._replace(samples=(SAMPLE, SAMPLE)))
    llm = FakeLLMClient()
    assert main(["--function", "correction", "--repeat", "3"], llm) == 0
    assert not llm.calls
    assert "6 samples, 6 to 12 requests" in capsys.readouterr().out


def test_exit_code_and_table(env, capsys, monkeypatch):
    monkeypatch.setitem(FUNCTIONS, "correction", FUNCTIONS["correction"]._replace(samples=(SAMPLE,)))
    arguments = ["--function", "correction", "--model", "other", "--effort", "off", "--yes"]
    assert main(arguments, corrected(("行かないでした", "行きませんでした", "error"))) == 0
    output = capsys.readouterr().out
    assert "correction: other, reasoning off" in output
    assert "1 of 1 passed, 1 requests" in output
    assert main(arguments, corrected()) == 1
    assert "no error at 行かないでした" in capsys.readouterr().out


def test_held_out_samples(env, capsys, monkeypatch, tmp_path):
    samples = (SAMPLE, replace(SAMPLE, name="other", level="N1", is_held_out=True))
    monkeypatch.setitem(FUNCTIONS, "correction", FUNCTIONS["correction"]._replace(samples=samples))
    levels = []
    monkeypatch.setitem(
        FUNCTIONS,
        "correction",
        FUNCTIONS["correction"]._replace(
            check=lambda assistant, sample: (
                levels.append(assistant.settings.level) or check_correction(assistant, sample)
            )
        ),
    )
    arguments = ["--level", "N2", "--output", str(tmp_path / "new" / "answers.jsonl"), "--yes"]
    assert main(["--function", "correction", *arguments], corrected()) == 1
    assert main(["--held-out", *arguments], corrected(("行かないでした", "行くでした", "error"))) == 1
    assert levels == ["N2", "N1"]
    output = capsys.readouterr().out
    assert "1 mistakes, 1 missed, 0 wrong fix" in output and "1 mistakes, 0 missed, 1 wrong fix" in output
    lines = [json.loads(line) for line in (tmp_path / "new" / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(line["sample"], line["answer"]) for line in lines] == [
        ("past", TEXT),
        ("other", "昨日は行くでした。犬が好きです。"),
    ]


def test_options():
    assert with_options(SETTINGS, None, None, "en", "N2") == replace(SETTINGS, level="N2")
    changed = with_options(SETTINGS, "other", "off", "de", "N5")
    assert (set(changed.models.values()), changed.language, changed.level) == ({("other", None)}, "de", "N5")
    assert set(with_options(SETTINGS, None, "high", "en", "N2").models.values()) == {(DEFAULT_MODEL, "high")}


def test_repeat_must_be_positive():
    with pytest.raises(SystemExit):
        main(["--repeat", "0"])


def test_nothing_is_sent_without_a_key(monkeypatch, capsys):
    monkeypatch.setattr(evaluate_prompts, "load_settings", Settings)
    assert main([]) == 0
    assert main(["--yes"]) == 2
    assert "LLM_API_KEY is not set" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("level", "answer", "reason"),
    [
        ("N5", "Use 「よやく」 for a table in a restaurant.", None),
        ("N5", "Use 「予約」 for a 「席」 in a restaurant.", "the learner cannot read these Kanji: 予, 席"),
        ("N5", "It is about a table in a restaurant.", "answered It is about a table in a restaurant."),
        ("N2", "予約は、店の席を前もって取ることです。", None),
    ],
)
def test_answer_in_the_chat(level, answer, reason):
    settings = replace(SETTINGS, level=level, language="en")
    sample = ChatSample("reservation", "What is the difference?", ("予約", "よやく"))
    result = check_chat(Assistant(FakeLLMClient(stream_text=answer), settings), sample)
    assert result is None if reason is None else result and result.startswith(reason)


def test_beginners_get_no_suggestions():
    text = "私は学生です。私は東京に住んでいます。"
    sample = CorrectionSample("unnatural", text, unnatural=("私は",))

    def _check(corrected_text, edits, summary):
        answer = TranslatedCorrection(
            is_japanese=True,
            intended_meaning=text,
            corrected_text=corrected_text,
            edits=edits,
            summary=summary,
            translation="I am a student.",
        )
        settings = replace(SETTINGS, level="N5", language="en")
        return _reason(Assistant(FakeLLMClient({TranslatedCorrection: lambda: answer}), settings), sample)

    assert _check(text, [], "") is None
    edit = Edit(original="。私は東京", corrected="。東京", kind="suggestion", explanation="Leave it out.")
    assert "unexpected suggestion" in _check("私は学生です。東京に住んでいます。", [edit], "Well done.")
