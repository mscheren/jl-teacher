from typing import Any

import pytest

from jl_teacher.llm.schemas.correction import Edit
from jl_teacher.services import edits as edits_module
from jl_teacher.services.edits import Fit, build_segments, comparable


def _place(text, edits, target):
    """Segments in the compact form before[removed|added]after, and the fit."""
    edits = [Edit(original=old, corrected=new, kind="error", explanation="説明です。") for old, new in edits]
    result: Any = build_segments(text, edits, target)
    segments, fit = result
    if segments:
        assert "".join(s.get("text") or s["before"] + s["removed"] + s["after"] for s in segments) == text
    marked = "".join(s.get("text") or f"{s['before']}[{s['removed']}|{s['added']}]{s['after']}" for s in segments)
    return marked, fit


@pytest.mark.parametrize(
    ("text", "edits", "target", "expected"),
    [
        (
            "行かないでした。",
            [("行かないでした", "行きませんでした")],
            "行きませんでした。",
            "[行かないでした|行きませんでした]。",
        ),
        ("学校行く", [("学校", "学校に"), ("行く", "行きます")], "学校に行きます", "学校[|に][行く|行きます]"),
        ("寒いだです", [("寒いだです", "寒いです")], "寒いです", "寒い[だ|]です"),
        ("私は私は行く", [("私は", "")], "私は行く", "[私は|]私は行く"),
        ("毎日 練習", [("毎日 練習", "毎日練習")], "毎日練習", "毎日[ |]練習"),
        ("よい", [], "よい", "よい"),
        # the same particle several times: the place that leads to the corrected text is marked
        ("私は毎日は学校は行く", [("は", "に")], "私は毎日は学校に行く", "私は毎日は学校[は|に]行く"),
        ("私は 学校は行く", [("は", "に")], "私は学校に行く", "私は 学校[は|に]行く"),
        # the first は also fits at first, but only the second one leads to the end of the text
        ("ははは", [("は", "はは"), ("は", "")], "ははは", "は[|は][は|]は"),
    ],
)
def test_edits_that_lead_to_the_corrected_text(text, edits, target, expected):
    assert _place(text, edits, target) == (expected, Fit.EXACT)


@pytest.mark.parametrize(
    ("text", "edits", "target", "expected"),
    [
        # adds a particle that is already there
        ("写真を取る", [("写真", "写真を"), ("取る", "撮る")], "写真を撮る", "写真を[取る|撮る]"),
        ("学校行く", [("駅", "駅に"), ("", "x"), ("学校", "学校に")], "学校に行く", "学校[|に]行く"),
        # nothing is left of the edits
        ("写真を撮る", [("写真", "写真を")], "写真を撮る", "写真を撮る"),
        ("写真 を撮る", [("写真", "写真を"), ("撮る", "を撮る")], "写真を撮る", "写真 を撮る"),
    ],
)
def test_edits_that_contradict_the_corrected_text_are_left_out(text, edits, target, expected):
    assert _place(text, edits, target) == (expected, Fit.PARTIAL)


@pytest.mark.parametrize("target", ["学校に行くよ", "学校行く"])
def test_unambiguous_edits_are_placed_without_a_matching_corrected_text(target):
    assert _place("学校行く", [("学校", "学校に")], target) == ("学校[|に]行く", Fit.UNVERIFIED)


@pytest.mark.parametrize("target", ["写真を撮るよ", "写真を取る"])
def test_unverified_edits_add_nothing_that_is_already_there(target):
    edits = [("写真", "写真を"), ("取る", "撮る")]
    assert _place("写真を取る", edits, target) == ("写真を[取る|撮る]", Fit.UNVERIFIED)


@pytest.mark.parametrize(
    ("text", "edits"),
    [
        ("学校行く", [("駅", "駅に")]),
        ("学校行く", [("駅", "駅に"), ("学校", "学校に")]),  # one phrase is missing
        ("学校行く", [("", "に")]),
        ("学校行く", [("行く", "行きます"), ("学校", "学校に")]),  # wrong order
        ("私は学校は行く", [("は", "に")]),  # ambiguous
        ("学校行く", []),  # the changes are missing
        ("学校に行く", [("学校", "学校に")]),  # the edit is superfluous and the changes are missing
    ],
)
def test_edits_that_cannot_be_placed(text, edits):
    assert _place(text, edits, "xx") == ("", Fit.NONE)


def test_segment_of_an_edit():
    edit = Edit(original="持つ", corrected="飼う", kind="suggestion", explanation=" 説明です。 ")
    parts = {"before": "", "removed": "持つ", "added": "飼う", "after": ""}
    assert build_segments("犬を持つ", [edit], "犬を飼う")[0] == [
        {"kind": "correct", "text": "犬を"},
        {"kind": "suggestion", **parts, "explanation": "説明です。"},
    ]


def test_many_repeated_words_are_placed_quickly():
    text = "は" * 2000
    assert _place(text, [("は", "が")] * 30, "x")[1] == Fit.NONE
    assert _place(text, [("は", "はが")] * 30, "は" * 2000 + "が" * 29)[1] == Fit.NONE


def test_search_stops_at_the_limit(monkeypatch):
    searched = 0

    class Text(str):
        def find(self, *args):
            nonlocal searched
            searched += 1
            return super().find(*args)

    monkeypatch.setattr(edits_module, "MAX_ATTEMPTS", 500)
    word = "ラーメン"
    edits = [Edit(original=word, corrected=word * 2, kind="error", explanation="説明です。")] * 10
    assert build_segments(Text(word * 400), edits, word * 411) == ([], Fit.NONE)
    assert searched <= 4 * (500 + len(edits))  # two searches with up to two calls per attempt


def test_long_natural_text_stays_far_below_the_limit(monkeypatch):
    monkeypatch.setattr(edits_module, "MAX_ATTEMPTS", edits_module.MAX_ATTEMPTS // 40)
    sentence = "私は昨日友達と学校は行きましたが、駅の前で母を待っていました。"
    text = sentence * 60
    edits = [("は", "に") if number % 2 else ("は", "が") for number in range(120)]
    assert len(text) > 1800
    assert _place(text, edits, text.replace("私は", "私が").replace("学校は", "学校に"))[1] == Fit.EXACT


def test_comparable_ignores_whitespace_and_width():
    assert comparable("はい ！\n１") == comparable("はい!1")
