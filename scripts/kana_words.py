"""Counts common words that a text writes in Kana although learners at N3 know their Kanji."""

import re
from collections import Counter

# Kana and Kanji of words whose Kana have no other common meaning. Inflected words end where they are distinct.
KANA_WORDS = {
    "しごと": "仕事",
    "べんきょう": "勉強",
    "がっこう": "学校",
    "せんせい": "先生",
    "でんしゃ": "電車",
    "でんわ": "電話",
    "じかん": "時間",
    "しゅうまつ": "週末",
    "ともだち": "友達",
    "かぞく": "家族",
    "たべる": "食べる",
    "たべま": "食べま",
    "たべて": "食べて",
    "たべた": "食べた",
    "たべな": "食べな",
    "のみもの": "飲み物",
    "りょこう": "旅行",
    "びょういん": "病院",
    "かいしゃ": "会社",
    "てんき": "天気",
    "えいが": "映画",
    "おんがく": "音楽",
    "しゃしん": "写真",
    "りょうり": "料理",
    "いそがし": "忙し",
    "たのし": "楽し",
    "あたらし": "新し",
    "おもしろ": "面白",
    "むずかし": "難し",
    "おおき": "大き",
    "ちいさ": "小さ",
    "はたら": "働",
    "じゅぎょう": "授業",
    "しゅくだい": "宿題",
    "まいにち": "毎日",
    "らいしゅう": "来週",
    "せんしゅう": "先週",
    "にほんご": "日本語",
    "しつもん": "質問",
    "じゅんび": "準備",
    "けいかく": "計画",
    "れんしゅう": "練習",
    "つくり": "作り",
    "あるいて": "歩いて",
}
OTHER_WORDS = re.compile("てんきん|てんきょ|かいしゃく")  # start like a word of the list
WORDS = re.compile("|".join(sorted((*KANA_WORDS, *KANA_WORDS.values()), key=len, reverse=True)))


def count_kana_words(text: str) -> dict[str, int]:
    """Count how the words of the list are written.

    Args:
        text: Texts for the learner.

    Returns:
        The number of words in Kana and in Kanji.
    """
    counts = Counter(word in KANA_WORDS for word in WORDS.findall(OTHER_WORDS.sub("", text)))
    return {"words in kana": counts[True], "words in kanji": counts[False]}
