"""Words in the answers of Jotoba (data: JMdict of the EDRDG, CC BY-SA 4.0).

The answers also contain English translations. They are not part of these models, because they must never be shown.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from jl_teacher.kana import is_kanji, to_katakana

PARTS_OF_SPEECH = {
    "Adjective": "形容詞",
    "Adverb": "副詞",
    "AdverbTo": "副詞",
    "Auxilary": "助動詞",
    "AuxilaryAdj": "助動詞",
    "AuxilaryVerb": "助動詞",
    "Conjunction": "接続詞",
    "Counter": "助数詞",
    "Expr": "表現",
    "Interjection": "感動詞",
    "Noun": "名詞",
    "Numeric": "数詞",
    "Particle": "助詞",
    "Prefix": "接頭辞",
    "Pronoun": "代名詞",
    "Suffix": "接尾辞",
    "Verb": "動詞",
}
KINDS_OF_ADJECTIVES = {"Na": "形容動詞", "Nari": "形容動詞", "Taru": "形容動詞", "PreNoun": "連体詞", "No": "名詞"}


@dataclass(frozen=True)
class WordEntry:
    """A word that the dictionary contains."""

    spelling: str
    reading: str  # in Kana
    parts_of_speech: list[str]  # in Japanese, of the first meaning


class _Reading(BaseModel):
    kana: str
    kanji: str | None = None


class _Sense(BaseModel):
    pos: list[str | dict[str, object]] = []


class _Word(BaseModel):
    reading: _Reading
    senses: list[_Sense] = []


class WordResponse(BaseModel):
    """An answer to a search for words, the best match first."""

    words: list[_Word]


def _part_of_speech(value: str | dict[str, object]) -> str | None:
    """The Japanese name of a part of speech such as "Expr" or {"Adjective": "Na"}, None if it is not known."""
    if isinstance(value, str):
        return PARTS_OF_SPEECH.get(value)
    name, kind = next(iter(value.items()), ("", None))
    if name == "Adjective" and isinstance(kind, str):
        return KINDS_OF_ADJECTIVES.get(kind, PARTS_OF_SPEECH[name])
    return PARTS_OF_SPEECH.get(name)


def _entry(word: _Word) -> WordEntry:
    names = [_part_of_speech(value) for sense in word.senses[:1] for value in sense.pos]
    return WordEntry(
        word.reading.kanji or word.reading.kana, word.reading.kana, list(dict.fromkeys(name for name in names if name))
    )


def _similarity(entry: WordEntry, spelling: str, reading: str) -> int:
    """How well an entry fits a word: 3 spelling and reading, 2 spelling, 1 other spelling of the word, 0 not."""
    same_reading = to_katakana(entry.reading) == to_katakana(reading)
    if spelling == entry.spelling or to_katakana(spelling) == to_katakana(entry.reading):
        return 3 if same_reading else 2
    # 木洩れ日 and 木漏れ日 have the reading and a Kanji in common, 橋 and 箸 only the reading
    return int(same_reading and any(is_kanji(char) and char in entry.spelling for char in spelling))


def best_match(response: WordResponse, spelling: str, reading: str) -> WordEntry | None:
    """The entry that fits a word best.

    Args:
        response: The answer of the dictionary.
        spelling: The dictionary form as it is usually written.
        reading: The reading in Kana.

    Returns:
        The entry, None if the answer only contains other words.
    """
    entries = [_entry(word) for word in response.words]
    best = max(entries, key=lambda entry: _similarity(entry, spelling, reading), default=None)
    return best if best and _similarity(best, spelling, reading) else None
