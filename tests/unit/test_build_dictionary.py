"""Creation of the shipped dictionary from the data of the Wiktionary."""

import bz2
import gzip
import json

import pytest

from jl_teacher.dictionary.definitions import DefinitionDictionary
from scripts import kana_spellings
from scripts.build_dictionary import build, read
from scripts.kana_spellings import plain, sections, split_spellings

PAGE = """=={{L|ja}}==
==={{adjective}}:熱い===
{{ja-adj}}【[[熱]]い、[[灼]]い】
#{{context|x}}物の[[温度]]が[[たかい|高い]]。
#* 例【例】
===={{syn}}====
* 【[[冷]]い】
==={{adjective}}:厚い===
'''あつい'''【{{おくりがな2|厚|あつ|い|あつい}}、語義2に関しては「[[篤]]い」とも】
#[[いた|板]]が厚い。<ref>【注】</ref>
==={{noun}}===
# 名詞。
=={{L|ojp}}==
===形容詞===
'''あつい'''【[[暑]]い】
# 古語。
"""


def _entry(word, *glosses, forms=(), pos_title="名詞", **values):
    senses = [{"glosses": [gloss] if isinstance(gloss, str) else gloss} for gloss in glosses]
    forms = [{"form": form, "tags": [tag]} if tag else {"form": form} for form, tag in forms]
    return {"word": word, "lang_code": "ja", "pos_title": pos_title, "senses": senses, "forms": forms, **values}


@pytest.fixture
def find(tmp_path):
    """Build a dictionary from entries and search in it."""

    def run(entries, spelling, reading="", spellings_by_page=None):
        build(entries, spellings_by_page or {}, tmp_path / "result.db")
        found = DefinitionDictionary(tmp_path / "result.db").find([spelling], reading)
        return found and found.meanings

    return run


def test_sections():
    assert sections(PAGE, "あつい") == [
        (["熱い", "灼い"], {"物の温度が高い"}),
        (["厚い", "篤い"], {"板が厚い"}),
    ]


def test_plain_text_ignores_notes_and_characters_of_the_markup():
    assert plain("（比喩） 「人」が、Aで動く。") == "人がで動く"


def test_dump(tmp_path):
    text = PAGE.replace("<", "&lt;")
    pages = "".join(f"<page><title>{title}</title><text>{text}</text></page>" for title in ("あつい", "熱い", "Atsui"))
    (tmp_path / "dump.xml.bz2").write_bytes(bz2.compress(f'<mediawiki xmlns="x">{pages}</mediawiki>'.encode()))
    assert [headword for headword, _ in kana_spellings.read(tmp_path / "dump.xml.bz2")] == ["あつい"]


def test_entries(tmp_path):
    entries = [_entry("傘", "雨を防ぐもの。"), {"title": "かさ", "redirect": "傘"}]
    with gzip.open(tmp_path / "entries.gz", "wt", encoding="utf-8") as file:
        file.write("\n".join(map(json.dumps, entries)))
    assert list(read(tmp_path / "entries.gz")) == entries


def test_meanings_of_a_section_get_its_spellings(find):
    entries = [_entry("あつい", "物の温度が高い。"), _entry("あつい", "板が厚い。"), _entry("厚い", "あついを参照。")]
    pages = {"あつい": sections(PAGE, "あつい")}
    assert find(entries, "厚い", "あつい", pages) == ["板が厚い。"]
    assert find(entries, "灼い", "あつい", pages) == ["物の温度が高い。"]


def test_spellings_from_the_entry(find):
    entries = [
        _entry("たつ", "辰。", "方角。", forms=[("竜", "kanji")]),
        _entry("たつ", "切断する。", forms=[("たつ【断つ", "canonical"), ("絶つ", None), ("たた", "godan")]),
        _entry("たつ", "（建つ）造られる。"),
        _entry("建つ", "たつの漢字表記。"),
    ]
    assert find(entries, "竜", "たつ") == ["辰。", "方角。"]
    assert find(entries, "絶つ", "たつ") == ["切断する。"]
    assert find(entries, "建つ", "たつ") == ["（建つ）造られる。"]


@pytest.mark.parametrize(
    "text", ["たべるの漢字表記。", "「たべる」に同じ。", "たべる　参照", "たべると同じ。", "たべる"]
)
def test_text_that_names_another_headword_is_a_link(find, text):
    assert find([_entry("食べる", text), _entry("たべる", "飲み込む。")], "食べる", "たべる") == ["飲み込む。"]


def test_links_of_the_source(find):
    target = _entry("たべる", "飲み込む。")
    form_of = _entry("食べる", pos_title="動詞")
    form_of["senses"] = [{"glosses": ["たべるの活用。"], "form_of": [{"word": "たべる"}]}]
    assert find([form_of, target], "食べる", "たべる") == ["飲み込む。"]
    assert find([{"title": "喰べる", "redirect": "たべる"}, target], "喰べる", "たべる") == ["飲み込む。"]


@pytest.mark.parametrize(
    "entry",
    [
        _entry("傘", "傘。"),
        _entry("傘", "（かさ）"),
        _entry("傘", "umbrella"),
        _entry("傘", "不明の漢字表記。"),
        _entry("傘", "「さす」の連用形。"),
        _entry("傘", "日本語姓（名字）の一つ。"),
        _entry("傘", "名字。", pos_title="人名"),
        _entry("傘", "中国語の定義。", lang_code="zh"),
        _entry("傘"),
    ],
)
def test_no_definition(find, entry):
    assert find([entry], "傘") is None


def test_readings(find):
    entry = _entry(
        "人気", "（ニンキ）好まれること。", ["（ひとけ/ジンキ）", "人の気配。"], "人間らしさ。", "（古語）気性。"
    )
    entry["forms"] = [
        {"form": "にんき", "tags": ["transliteration"]},
        {"form": "キ", "tags": ["transliteration", "on"]},
    ]
    assert find([entry], "人気", "にんき") == ["（ニンキ）好まれること。", "人間らしさ。", "（古語）気性。"]
    assert find([entry], "人気", "ひとけ") == ["人の気配。"]
    assert find([entry], "人気", "き") is None


def test_same_meaning_appears_once(find):
    assert find([_entry("傘", "雨具。", "雨具。"), _entry("傘", "雨具。")], "傘") == ["雨具。"]


@pytest.mark.parametrize("text", ["灰色。[from early 1400s]", "(gray/grey) 灰色。", "灰色。http://example.org/a?b=1"])
def test_english_notes_are_removed(find, text):
    assert find([_entry("グレイ", text)], "グレイ") == ["灰色。"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("暮（ら）す", ["暮らす", "暮す"]),
        ("暮 らす", ["暮らす", "暮"]),
        ("暮らす、暮す", ["暮らす", "暮す"]),
        ("暮らす 暮す", ["暮らす暮す", "暮らす", "暮す"]),
        ("古語では暮らしき", []),
    ],
)
def test_split_spellings(text, expected):
    assert sorted(split_spellings(text, "くらす")) == sorted(expected)


def test_word_that_the_text_only_mentions_is_no_link(find):
    bird = _entry("小鳥", pos_title="名詞")
    bird["senses"] = [{"glosses": ["（「ことり」の漢字表記）小さな鳥。すずめなど。"], "form_of": [{"word": "すずめ"}]}]
    assert find([bird, _entry("すずめ", "鳥の一種。")], "小鳥", "ことり") == [bird["senses"][0]["glosses"][0]]


def test_synonym_is_a_link_if_there_is_nothing_else(find):
    entries = [_entry("無常", "変わること。", "死。"), _entry("ピース", "無常。"), _entry("死", "命が無くなること。")]
    assert find(entries, "無常", "むじょう") == ["変わること。", "死。"]
    assert find(entries, "ピース", "ピース") == ["変わること。", "死。"]


def test_noun_from_an_inflected_form_is_a_definition(find):
    assert find([_entry("呪い", "（「のろう」の連用形名詞化）呪うこと。")], "呪い")
    assert find([_entry("取り調べ", "「取り調べる」の未然・連用形。")], "取り調べ") is None
