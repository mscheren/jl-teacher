"""The search for definitions. New data is checked by scripts/dictionary_checks.py."""

import pytest

from jl_teacher.dictionary.definitions import DefinitionDictionary, Definitions
from scripts.build_dictionary import Page, write

PAGES = {
    "傘": Page({("（かさ）雨を防ぐもの。", "カサ", ""): None}, {}),
    "食べる": Page({}, {"たべる": None}),
    "たべる": Page({("口に入れて飲み込む。", "", "食べる"): None}, {}),
    "たべる人": Page({}, {"食べる": None}),
    "大食漢": Page({}, {"たべる人": None}),
    "大家": Page({("（たいか）優れている人。", "タイカ", ""): None, ("（おおや）家主。", "オオヤ", ""): None}, {}),
    "上手": Page({("巧みであること。", "", ""): None}, {"うわて": None, "かみて": None}),
    "上手い": Page({("味が良い。", "", ""): None}, {}),
    "うわて": Page({("川の上流の方。", "", "上手"): None}, {}),
    "かみて": Page({("舞台の右側。", "", "上手"): None}, {}),
    "厚い": Page({}, {"あつい": None}),
    "篤い": Page({}, {"あつい": None}),
    "部厚い": Page({}, {"あつい": None}),
    "あつい": Page(
        {("温度が高い。", "", "熱い"): None, ("幅がある。", "", "厚い"): None, ("古語。", "", ""): None}, {}
    ),
    "ピース": Page({}, {"平和": None}),
    "平和": Page({("争いがないこと。", "ヘイワ", ""): None}, {}),
    "右": Page({}, {"左": None}),
    "左": Page({}, {"右": None}),
}


@pytest.fixture
def dictionary(tmp_path) -> DefinitionDictionary:
    write(PAGES, tmp_path / "test dictionary.db")
    return DefinitionDictionary(tmp_path / "test dictionary.db")


@pytest.mark.parametrize(
    ("spellings", "reading", "headword", "meanings"),
    [
        (["傘"], "かさ", "傘", ["（かさ）雨を防ぐもの。"]),
        (["食べる"], "たべる", "たべる", ["口に入れて飲み込む。"]),
        (["不明", "傘"], "かさ", "傘", ["（かさ）雨を防ぐもの。"]),
        (["大家"], "おおや", "大家", ["（おおや）家主。"]),
        (["大家"], "", "大家", ["（たいか）優れている人。", "（おおや）家主。"]),
        (["上手"], "じょうず", "上手", ["巧みであること。"]),
        (["上手"], "カミテ", "かみて", ["舞台の右側。"]),
        (["上手", "上手い"], "かみて", "かみて", ["舞台の右側。"]),  # a link goes before the next spelling
        (["食べる"], "", "たべる", ["口に入れて飲み込む。"]),
        (["厚い"], "あつい", "あつい", ["幅がある。"]),
        (["熱っぽい", "熱い"], "あつい", "あつい", ["温度が高い。"]),
        (["部厚い"], "あつい", "あつい", ["幅がある。"]),  # variant of a spelling on the page
        (["あつい"], "あつい", "あつい", ["温度が高い。", "幅がある。", "古語。"]),
        (["ピース"], "ピース", "平和", ["争いがないこと。"]),  # synonym with another reading
        (["熱い"], "あつい", "あつい", ["温度が高い。"]),  # no page of its own, found by the reading
    ],
)
def test_find(dictionary, spellings, reading, headword, meanings):
    assert dictionary.find(spellings, reading) == Definitions(headword, meanings)


@pytest.mark.parametrize(
    ("spellings", "reading"),
    [
        (["不明"], "ふめい"),
        (["篤い"], "あつい"),  # refers to a page that only names other spellings
        (["暑い"], "あつい"),  # the page of the reading does not name this spelling
        (["大家"], "たいけ"),  # only other readings
        (["大食漢"], "たいしょくかん"),  # three links
        (["右"], "みぎ"),  # links in a circle
        ([], ""),
    ],
)
def test_no_definition(dictionary, spellings, reading):
    assert dictionary.find(spellings, reading) is None


@pytest.mark.parametrize(
    ("spelling", "reading", "expected"),
    [
        ("大家", "おおや", True),
        ("大家", "タイカ", True),
        ("大家", "たい", False),
        ("食べる", "タベル", True),  # the page in Kana that it refers to
        ("上手", "じょうず", False),  # the page names no reading
        ("不明", "ふめい", False),
    ],
)
def test_has_reading(dictionary, spelling, reading, expected):
    assert dictionary.has_reading(spelling, reading) is expected


def test_page_that_names_the_word_goes_first(tmp_path):
    pages = {
        "がん": Page({("鳥の一種。", "", ""): None}, {}),
        "癌": Page({("悪性の腫瘍。", "", "がん"): None}, {}),
    }
    write(pages, tmp_path / "pages.db")
    found = DefinitionDictionary(tmp_path / "pages.db").find(["がん", "癌"], "がん")
    assert found is not None and found.headword == "癌"
