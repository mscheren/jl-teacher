"""The shipped dictionary and the search in it."""

import sqlite3
from contextlib import closing

import pytest

from jl_teacher.dictionary.definitions import DEFINITIONS_PATH, DefinitionDictionary, Definitions
from jl_teacher.kana import contains_japanese
from scripts.build_dictionary import Page, write

PAGES = {
    "傘": Page({("（かさ）雨を防ぐもの。", "カサ", ""): None}, {}),
    "食べる": Page({}, {"たべる": None}),
    "たべる": Page({("口に入れて飲み込む。", "", "食べる"): None}, {}),
    "たべる人": Page({}, {"食べる": None}),
    "大食漢": Page({}, {"たべる人": None}),
    "大家": Page({("（たいか）優れている人。", "タイカ", ""): None, ("（おおや）家主。", "オオヤ", ""): None}, {}),
    "上手": Page({("巧みであること。", "", ""): None}, {"うわて": None, "かみて": None}),
    "うわて": Page({("川の上流の方。", "", "上手"): None}, {}),
    "かみて": Page({("舞台の右側。", "", "上手"): None}, {}),
    "厚い": Page({}, {"あつい": None}),
    "篤い": Page({}, {"あつい": None}),
    "部厚い": Page({}, {"あつい": None}),
    "あつい": Page(
        {("温度が高い。", "", "熱い"): None, ("幅がある。", "", "厚い"): None, ("古語。", "", ""): None}, {}
    ),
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
        (["厚い"], "あつい", "あつい", ["幅がある。"]),
        (["熱っぽい", "熱い"], "あつい", "あつい", ["温度が高い。"]),
        (["部厚い"], "あつい", "あつい", ["幅がある。"]),  # variant of a spelling on the page
        (["あつい"], "あつい", "あつい", ["温度が高い。", "幅がある。", "古語。"]),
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
    ("spelling", "reading", "start"),
    [
        ("居酒屋", "いざかや", "簡単な料理"),
        ("木漏れ日", "こもれび", "木の葉や枝の間から"),
        ("お疲れ様", "おつかれさま", "相手の労苦"),
        ("面倒くさい", "めんどうくさい", "物事をこなすのが大変"),
        ("空気を読む", "くうきをよむ", "その場の雰囲気"),
        ("改札", "かいさつ", "駅や施設の出入口"),
        ("厚い", "あつい", "板や紙"),
        ("暑い", "あつい", "多くの場合不快"),
        ("建つ", "たつ", "建造物"),
        ("大家", "おおや", "（おおや）貸家の持ち主"),
        ("スマホ", "スマホ", "タッチパネル"),
        ("やばい", "やばい", "あやうい"),
        ("パン", "パン", "小麦粉"),
        ("ボタン", "ボタン", "衣服の合わせ目"),
        ("これ", "これ", "時間的、または距離的に"),
        ("ガス", "ガス", "気体"),
        ("待つ", "まつ", "目的とする物事"),
        ("暮らす", "くらす", "時を過ごす"),
        ("洗う", "あらう", ""),
        ("蕎麦", "そば", "タデ科"),
        ("呪い", "のろい", "（「のろう」の連用形名詞化）呪うこと"),
        ("小鳥", "ことり", "（「ことり」の漢字表記）小さな鳥"),
        ("焼き芋", "やきいも", "さつまいも"),
        ("太もも", "ふともも", "足の付け根"),
        ("取り出す", "とりだす", "中から取って"),
        ("ピース", "ピース", "（戦や災い"),
        ("クジラ", "クジラ", "哺乳綱"),
        ("組み合わせ", "くみあわせ", "組み合わせること"),
    ],
)
def test_shipped_file(spelling, reading, start):
    """New data must not lose what these words need: links, readings and spellings."""
    found = DefinitionDictionary().find([spelling], reading)
    assert found is not None
    assert found.meanings[0].startswith(start)


@pytest.mark.parametrize(
    ("spelling", "reading"), [("掃く", "はく"), ("梅雨", "つゆ"), ("取得", "しゅとく"), ("人たち", "ひとたち")]
)
def test_shipped_file_has_no_meaning_of_a_homophone(spelling, reading):
    assert DefinitionDictionary().find([spelling], reading) is None


def test_page_that_names_the_word_goes_first():
    found = DefinitionDictionary().find(["がん", "癌"], "がん")
    assert found is not None and found.headword == "癌"


def test_shipped_file_contains_only_japanese():
    with closing(sqlite3.connect(DEFINITIONS_PATH)) as conn:
        texts = [text for (text,) in conn.execute("SELECT text FROM definitions")]
    assert len(texts) > 150_000
    assert all(map(contains_japanese, texts))
