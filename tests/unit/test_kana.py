import pytest

from jl_teacher.kana import contains_kanji, is_hiragana_reading, is_kanji, is_katakana_reading, to_katakana


@pytest.mark.parametrize("char", ["日", "語", "㐀", "豈", "𠀋"])
def test_is_kanji_accepts_ideographs(char):
    assert is_kanji(char)


@pytest.mark.parametrize("char", ["あ", "ア", "A", "。", "々", "", "日本"])
def test_is_kanji_rejects_other_characters_and_non_single_strings(char):
    assert not is_kanji(char)


def test_contains_kanji():
    assert contains_kanji("ひらがなと漢字")
    assert not contains_kanji("ひらがな カタカナ Latin 123")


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
