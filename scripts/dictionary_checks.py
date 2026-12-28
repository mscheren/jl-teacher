"""Check of the data for the shipped dictionary."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.kana import contains_japanese

MIN_DEFINITIONS = 150_000
# (spelling, reading, start of the first definition): words that need the links, readings and spellings of the source
EXPECTED = (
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
)
# Words without a definition, for which only one of a homophone could be found
HOMOPHONES = (("掃く", "はく"), ("梅雨", "つゆ"), ("取得", "しゅとく"), ("人たち", "ひとたち"))


def data_problems(path: Path) -> Iterator[str]:
    """What speaks against using a file with definitions.

    Args:
        path: The database.

    Yields:
        One line per problem.
    """
    with closing(sqlite3.connect(path)) as conn:
        texts = [text for (text,) in conn.execute("SELECT text FROM definitions")]
    if len(texts) < MIN_DEFINITIONS:
        yield f"Only {len(texts)} definitions"
    yield from (f"Not Japanese: {text}" for text in texts if not contains_japanese(text))
    dictionary = DefinitionDictionary(path)
    for spelling, reading, start in EXPECTED:
        found = dictionary.find([spelling], reading)
        if found is None or not found.meanings[0].startswith(start):
            yield f"Other definition of {spelling}: {found and found.meanings[0]}"
    for spelling, reading in HOMOPHONES:
        if dictionary.find([spelling], reading):
            yield f"Definition of a homophone for {spelling}"
