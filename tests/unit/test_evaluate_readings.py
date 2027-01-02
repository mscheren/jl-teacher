"""scripts/evaluate_readings.py with fixed results of the word analysis."""

import pytest

from jl_teacher.number_readings import number_readings
from scripts.evaluate_readings import Word, _with_numbers, base_reading, compare, evaluate, parse
from scripts.reading_samples import DIFFICULT, SENTENCES

SAMPLE = "{日本語|にほんご}の{本|ほん}を{読|よ}んだ。"


def words(*parts):
    """Words that follow one another, given as (text, reading, is_confirmed)."""
    result, position = [], 0
    for text, reading, is_confirmed in parts:
        result.append(Word(position, position + len(text), reading, is_confirmed))
        position += len(text)
    return result


def test_samples_are_complete():
    for sample in (*SENTENCES, *DIFFICULT):
        assert parse(sample)[1]
    with pytest.raises(ValueError, match="without a reading"):
        parse("{私|わたし}は行く。")


def test_other_boundaries():
    """A word can be a part of a token or consist of several ones."""
    found = words(
        ("日本", "ニホン", True),
        ("語", "ゴ", False),
        ("の", "ノ", False),
        ("本を", "ホンヲ", True),
        ("読ん", "ヨン", True),
        ("だ。", "ダ。", False),
    )
    results = list(compare(SAMPLE, found))
    assert [(result.text, result.is_right, result.is_confirmed) for result in results] == [
        ("日本語", True, False),
        ("本", True, True),
        ("読", True, True),
    ]


def test_several_readings():
    sample = "{明日|あした|あす}、{行|い}く。"
    for reading, is_right in (("アス", True), ("アシタ", True), ("ミョウニチ", False)):
        results = list(compare(sample, words(("明日", reading, True), ("、", "、", False), ("行く", "イク", True))))
        assert [result.is_right for result in results] == [is_right, True]


@pytest.mark.parametrize(
    ("surface", "reading", "base", "expected"),
    [
        ("食べ", "タベ", "食べる", "タベる"),
        ("行っ", "イッ", "行く", "イく"),
        ("辛く", "ツラク", "辛い", "ツラい"),
        ("来", "キ", "来る", "クル"),
        ("本", "ホン", "本", "ホン"),
    ],
)
def test_base_reading(surface, reading, base, expected):
    assert base_reading(surface, reading, base) == expected


def test_sums(capsys):
    found = words(
        ("日本語", "ニホンゴ", True),
        ("の", "ノ", True),
        ("本", "モト", True),
        ("を", "ヲ", True),
        ("読ん", "ヨン", False),
    )
    assert evaluate("Test", [SAMPLE], lambda _: found) == pytest.approx(2 / 3)
    output = capsys.readouterr().out
    assert "モト instead of ほん, confirmed" in output
    assert "2 confirmed (66.7%), 1 of them wrong" in output


@pytest.mark.parametrize(
    ("text", "parts", "expected"),
    [
        ("20日", [("20", "20"), ("日", "ニチ")], ["はつか"]),
        ("一日中", [("一日中", "イチニチジュウ")], ["いちにち", "ジュウ"]),
        ("3年生", [("3", "3"), ("年生", "ネンセイ")], ["さんねん", "セイ"]),
        ("主一人", [("主一", "シュイチ"), ("人", "ヒト")], ["シュイチ", "ヒト"]),
        ("二本木", [("二本木", "ニホンギ")], ["にほん", "ギ"]),
        ("一匹目", [("一匹目", "ヒトメ")], ["ヒトメ"]),
    ],
)
def test_words_with_numbers(text, parts, expected):
    found = list(_with_numbers(words(*((*part, False) for part in parts)), number_readings(text)))
    assert [word.reading for word in found] == expected
    assert "".join(text[word.start : word.end] for word in found) == text
