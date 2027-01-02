"""Tests for the readings of dates and of numbers with counters."""

import pytest

from jl_teacher.number_readings import number_readings


@pytest.mark.parametrize(
    ("text", "readings"),
    [
        ("4月1日と九月二十日", ["しがつ", "ついたち", "くがつ", "はつか"]),
        ("1日に3回、十四日間", ["いちにち", "さんかい", "じゅうよっかかん"]),
        ("二十四日、17日、31日", ["にじゅうよっか", "じゅうしちにち", "さんじゅういちにち"]),
        ("4時10分から７時半", ["よじ", "じゅっぷん", "しちじ"]),
        ("一人、二人、十四人", ["ひとり", "ふたり", "じゅうよにん"]),
        ("一匹、3匹、六匹、四匹", ["いっぴき", "さんびき", "ろっぴき", "よんひき"]),
        ("300本、千本", ["さんびゃっぽん", "せんぼん"]),
        ("1冊、8個、三階、6か月", ["いっさつ", "はっこ", "さんがい", "ろっかげつ"]),
        ("二十歳、18歳", ["はたち", "じゅうはっさい"]),
        ("三十八度五分", ["さんじゅうはちど"]),
        ("3,600円、二万八千円、4円", ["さんぜんろっぴゃくえん", "にまんはっせんえん", "よえん"]),
        ("二〇二七年、一九九八年", ["にせんにじゅうななねん", "せんきゅうひゃくきゅうじゅうはちねん"]),
        ("三つ、二人だけ、一回", ["みっつ", "ふたり", "いっかい"]),
        ("1万本、一万匹、二千杯", ["いちまんぼん", "いちまんびき", "にせんばい"]),
        ("一千万円、1000円", ["いっせんまんえん", "せんえん"]),
        ("日時：4月の1日", ["しがつ", "ついたち"]),
        ("3分、三十分間、十分ほど", ["さんぷん", "さんじゅっぷんかん", "じゅっぷん"]),
    ],
)
def test_readings(text, readings):
    assert [found.reading for found in number_readings(text)] == readings


def test_places():
    text = "第一回は４月７日です。"
    assert [(text[found.start : found.end], found.reading) for found in number_readings(text)] == [
        ("４月", "しがつ"),
        ("７日", "なのか"),
    ]


NO_READING = """
準備は十分です。 二人前 三日月 13月 32日 0日 1.5時間 何人 日本
二三十日 二三日 五六本 四五回 2、3日 2〜3日 10:30分 三分の一 3分の2
二分する 五分五分 一人称 同一人物 唯一日本 世界一人気 一回り 一月ほど
一個人 一本気 三つ葉 四つん這い 二人三脚 1日に会いましょう。 一日から
""".split()


@pytest.mark.parametrize("text", NO_READING)
def test_no_reading(text):
    """Other words, unclear readings and numbers that no date can have."""
    assert not list(number_readings(text))
