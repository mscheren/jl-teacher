"""Japanese definitions from the Japanese Wiktionary (CC BY-SA 4.0), created by scripts/build_dictionary.py.

Table `definitions`: the meanings of a headword in the order of the page. `readings` are the readings of a meaning in
Katakana, `spellings` the Kanji spellings of a headword in Kana. Both are separated by spaces and empty if unknown.
Table `links`: headwords that a page refers to instead of a definition, for example from 食べる to たべる.
"""

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

from jl_teacher.kana import contains_kanji, is_kanji, to_katakana

DEFINITIONS_PATH = Path(__file__).with_name("definitions.db")
MAX_LINKS = 2  # that are followed one after another


@dataclass(frozen=True)
class Definitions:
    """The meanings of a word on the page of a headword, which can be another spelling of the word."""

    headword: str
    meanings: list[str]


@dataclass(frozen=True)
class _Word:
    spellings: Sequence[str]
    reading: str  # in Katakana
    has_kanji: bool  # in one of the spellings
    only_named: bool = False  # accept a page in Kana only if it names a spelling


class DefinitionDictionary:
    """Read access to the file with the definitions."""

    def __init__(self, path: Path = DEFINITIONS_PATH):
        self._uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"

    def find(self, spellings: Sequence[str], reading: str) -> Definitions | None:
        """The definitions of a word.

        Args:
            spellings: All known spellings of the word, the preferred one first.
            reading: In Kana. It selects the meanings if several words have the same spelling.

        Returns:
            The definitions, None if there are none.
        """
        word = _Word(spellings, to_katakana(reading), any(map(contains_kanji, spellings)))
        with closing(sqlite3.connect(self._uri, uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            # a page in Kana can belong to another word with the same reading, so pages that name the word go first
            for only_named in (True, False):
                for spelling in dict.fromkeys((*spellings, reading) if only_named else spellings):
                    if found := _find(conn, spelling, replace(word, only_named=only_named), MAX_LINKS):
                        return found
        return None

    def has_reading(self, spelling: str, reading: str) -> bool:
        """Whether a word can be read in this way.

        Args:
            spelling: The base form of the word.
            reading: In Kana.

        Returns:
            True if the page of the word names the reading. Many pages name none.
        """
        reading = to_katakana(reading)
        with closing(sqlite3.connect(self._uri, uri=True)) as conn:
            readings = conn.execute("SELECT readings FROM definitions WHERE headword = ?", (spelling,))
            targets = conn.execute("SELECT target FROM links WHERE headword = ?", (spelling,))
            return any(reading in row[0].split() for row in readings) or any(
                reading == to_katakana(row[0]) for row in targets
            )


def _rows(conn: sqlite3.Connection, headword: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT text, readings, spellings FROM definitions WHERE headword = ? ORDER BY number", (headword,)
    ).fetchall()


def _find(conn: sqlite3.Connection, headword: str, word: _Word, max_links: int) -> Definitions | None:
    """The definitions on the page of a headword or on a page that it refers to."""
    targets = [
        row["target"]
        for row in conn.execute("SELECT target FROM links WHERE headword = ? ORDER BY number", (headword,))
    ]
    exact = [target for target in targets if contains_kanji(headword) and to_katakana(target) == word.reading]
    rows = _rows(conn, headword)
    if not exact and (meanings := _select(rows, word, contains_kanji(headword))):
        return Definitions(headword, meanings)
    if max_links == 0 or (word.only_named and rows and not contains_kanji(headword)):
        return None
    if contains_kanji(headword) and word.reading:  # other targets in Kana are other words with the same spelling
        targets = exact or [target for target in targets if contains_kanji(target)]
    for target in targets:
        if found := _find(conn, target, word, max_links - 1):
            return found
        # a synonym has another reading
        if not contains_kanji(headword) and contains_kanji(target) and not word.has_kanji:
            if meanings := _select(_rows(conn, target), replace(word, reading=""), True):
                return Definitions(target, meanings)
    return None


def _select(rows: list[sqlite3.Row], word: _Word, is_kanji_page: bool) -> list[str]:
    """The meanings that belong to the word, as far as the page names spellings and readings."""
    named = [row for row in rows if set(row["spellings"].split()) & set(word.spellings)]
    if not named and not is_kanji_page:
        if word.only_named:
            return []
        if word.has_kanji and any(row["spellings"] for row in rows):  # 太もも is a variant of 太股
            kanji = set(filter(is_kanji, "".join(word.spellings)))
            rows = [row for row in rows if set(row["spellings"]) & kanji]
    return [
        row["text"]
        for row in named or rows
        if not word.reading or not row["readings"] or word.reading in row["readings"].split()
    ]
