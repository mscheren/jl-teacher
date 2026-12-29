import pytest

from jl_teacher.kana import (
    contains_chinese,
    contains_foreign_words,
    contains_japanese,
    contains_kanji,
    is_hiragana_reading,
    is_japanese_text,
    is_kana,
    is_kanji,
    is_katakana_reading,
    to_katakana,
    without_quotes,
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
        ("请用もったいない造一个句子。", False),
        ("中国語の「时」は日本語では「時」と書きます。", True),
        ("‘학교で行きます’가 아니라 ‘학교に行きます’라고 해야 합니다.", False),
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


@pytest.mark.parametrize(
    ("text", "found"),
    [("请注意安全。", True), ("安全に注意。", False), ("頰を叱られ、紙を剝がす。𠮟る", False), ("", False)],
)
def test_contains_chinese(text, found):
    assert contains_chinese(text) is found


@pytest.mark.parametrize(
    ("text", "rest"),
    [
        ("‘学校で’가 아니라 '学校に'라고 합니다.", " 가 아니라  라고 합니다."),
        ("L'exemple est は, pas l'autre.", "L'exemple est は, pas l'autre."),
    ],
)
def test_single_quotes_are_removed_unless_they_are_apostrophes(text, rest):
    assert without_quotes(text) == rest
