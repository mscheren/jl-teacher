import pytest

from jl_teacher.kana import (
    contains_foreign_words,
    contains_japanese,
    contains_kanji,
    is_hiragana_reading,
    is_japanese_text,
    is_kana,
    is_kanji,
    is_katakana_reading,
    to_katakana,
)


@pytest.mark.parametrize("char", ["日", "語", "㐀", "豈", "𠀋"])
def test_is_kanji_accepts_ideographs(char):
    assert is_kanji(char)


@pytest.mark.parametrize("char", ["あ", "ア", "A", "。", "々", "", "日本"])
def test_is_kanji_rejects_other_characters_and_non_single_strings(char):
    assert not is_kanji(char)


def test_contains_kanji():
    assert contains_kanji("ひらがなと漢字")
    assert not contains_kanji("ひらがな カタカナ Latin 123")


@pytest.mark.parametrize(
    ("char", "kana"),
    [("あ", True), ("ー", True), ("ｦ", True), ("ﾟ", True), ("･", False), ("日", False), ("a", False), ("ああ", False)],
)
def test_is_kana(char, kana):
    assert is_kana(char) is kana


@pytest.mark.parametrize(
    ("text", "found"),
    [("駅", True), ("desu です", True), ("ﾗｰﾒﾝ", True), ("watashi wa", False), ("한국어", False), ("", False)],
)
def test_contains_japanese(text, found):
    assert contains_japanese(text) is found


@pytest.mark.parametrize(
    ("text", "japanese"),
    [
        ("「station」は駅という意味です。", True),
        ("はい。", True),
        ("ﾗｰﾒﾝ ｸﾀﾞｻｲ", True),
        ("The particle は marks the topic.", False),
        ("今天天气很好，我们去公园吧。", False),
        ("“食べる”的意思是吃，例如「ご飯を食べる」。", False),
        ("助词は表示主题。", False),
        ("「I am going to the station」と言います。", True),
        ("「いきます」", True),
        ("123!", False),
        ("", False),
    ],
)
def test_is_japanese_text(text, japanese):
    assert is_japanese_text(text) is japanese


def test_to_katakana_converts_hiragana_only():
    assert to_katakana("にほんご") == "ニホンゴ"
    assert to_katakana("ゔぁ") == "ヴァ"
    assert to_katakana("カタカナー と 漢字 abc") == "カタカナー ト 漢字 abc"


@pytest.mark.parametrize(
    ("text", "valid"), [("キョウ", True), ("ケイ", True), ("きょう", False), ("", False), ("キ京", False)]
)
def test_is_katakana_reading(text, valid):
    assert is_katakana_reading(text) is valid


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ("た.べる", True),
        ("-び", True),
        ("ひがし", True),
        ("し強い.る", False),
        ("ヒ", False),
        (".", False),
        ("", False),
    ],
)
def test_is_hiragana_reading(text, valid):
    assert is_hiragana_reading(text) is valid


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("居酒屋", False),
        ("TシャツとCDとSNS、5 km。", False),
        ("駅 (train station)", True),
        ("「go up」という意味。", True),
        ("ＴＯ ｅａｔ", True),
        ("WASTEFULという意味。", True),
        ("居酒屋 (Bar)", True),
        ("これは бар です。", True),
        ("これは 술집 です。", True),
        ("αβ線はWebで調べる。", False),
        ("Website", True),
    ],
)
def test_contains_foreign_words(text, expected):
    assert contains_foreign_words(text) is expected
