"""Create the file with the Japanese definitions from the Japanese Wiktionary:

uv run python -m scripts.build_dictionary <entries> <dump>

entries: `raw-wiktextract-data.jsonl.gz` from https://kaikki.org/jawiktionary/rawdata.html, replaced regularly
dump: `jawiktionary-<date>-pages-articles.xml.bz2` from https://dumps.wikimedia.org/jawiktionary/ with the date of the
    entries. It takes about two minutes. Name the date in the README.
"""

import gzip
import json
import re
import sqlite3
import sys
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jl_teacher.dictionary.definitions import DEFINITIONS_PATH
from jl_teacher.kana import contains_japanese, contains_kanji, is_kana, to_katakana
from scripts import kana_spellings
from scripts.dictionary_checks import data_problems
from scripts.kana_spellings import Section, plain, split_spellings

SCHEMA = """
CREATE TABLE definitions (headword TEXT, number INTEGER, text TEXT NOT NULL, readings TEXT NOT NULL,
    spellings TEXT NOT NULL, PRIMARY KEY (headword, number)) WITHOUT ROWID;
CREATE TABLE links (headword TEXT, number INTEGER, target TEXT NOT NULL, PRIMARY KEY (headword, number)) WITHOUT ROWID;
"""
NAMES = ("人名",)  # sections about family names and first names, without a definition
NAME = re.compile(r"日本語姓|日本人の姓|姓の一つ|人名の一つ")
NOTE = re.compile(r"^[（(【]([^（()）【】]+)[)）】]")  # at the start of a definition, can contain readings or spellings
# English notes: time of the first use, original word at the start, address of a source
FOREIGN = re.compile(r"\s*\[from [^\]]*\]|^[(（][A-Za-z][A-Za-z /-]*[)）]\s*|https?://[!-~]+")
SEPARATORS = re.compile(r"[、,・/／\s【】]+")
FORMS = "(未然|連用|終止|連体|仮定|已然|命令)形?"
INFLECTION = re.compile(rf"^.{{1,15}}の{FORMS}([・、／/]{FORMS})*(?<=形).{{0,10}}$")
SPELLING = re.compile(r"の漢字表記([、。].{0,8})?$")
# a text that only names another headword, for example たべるの漢字表記。 or うわぎ　参照
LINK = re.compile(
    r"^[「『]?([^\s「」『』、。（）()]+?)[」』]?\s*"
    r"(の[^\s、。]{0,8}?(表記(ゆれ|揺れ)?|当て字|別形|異形|異体字)|の略語?|を?参照|[とに]同じ)?。?$"
)


@dataclass
class Page:
    """What the entries of a headword contain. Meanings: (text, readings, spellings)."""

    meanings: dict[tuple[str, str, str], None] = field(default_factory=dict)  # ordered and without duplicates
    links: dict[str, None] = field(default_factory=dict)


def _split(text: str) -> list[str]:
    return [part for part in SEPARATORS.split(text) if part]


def _note(text: str) -> list[str]:
    """The parts of a note at the start of a definition, for example あす and あした for （あす、あした）未来。"""
    match = NOTE.match(text)
    return _split(match[1]) if match else []


def _readings(text: str) -> str:
    """The readings in Katakana in the note of a definition."""
    parts = _note(text)
    return " ".join(map(to_katakana, parts)) if all(is_kana(char) for part in parts for char in part) else ""


def _spellings(entry: dict[str, Any], sections: Iterable[Section]) -> str:
    """The Kanji spellings of an entry for a headword in Kana. Inflected forms have other tags than spellings."""
    forms = [
        form["form"] for form in entry.get("forms", []) if form.get("tags", ["kanji"])[0] in ("kanji", "canonical")
    ]
    spellings = [part for form in forms for part in split_spellings(form, entry["word"])]
    texts = {plain(sense["glosses"][-1]) for sense in entry["senses"] if sense.get("glosses")} - {""}
    for names, definitions in sections:
        if texts & definitions:
            spellings += names
    return " ".join(dict.fromkeys(spellings))


def _is_reference(text: str, target: str) -> bool:
    """True if a text only names the target. The source also has a target if the text just mentions another word."""
    text = NOTE.sub("", text) or text
    return re.search(rf"{re.escape(target)}[」』]?\s*(の|[とに]同じ|を?参照|。?$)", text) is not None


def add_entry(pages: dict[str, Page], entry: dict[str, Any], sections: Iterable[Section]) -> None:
    """Add an entry to the page of its headword.

    Args:
        pages: The pages by headword, which are changed.
        entry: An entry of the source.
        sections: The spellings on this page with their definitions.
    """
    if "redirect" in entry:
        pages.setdefault(entry["title"], Page()).links[entry["redirect"]] = None
        return
    if entry["lang_code"] != "ja" or entry["pos_title"] in NAMES:
        return
    headword = entry["word"]
    page = pages.setdefault(headword, Page())
    # the readings of a single Kanji have further tags and do not tell which one a meaning has
    forms = [form["form"] for form in entry.get("forms", []) if form.get("tags") == ["transliteration"]]
    readings = " ".join(dict.fromkeys(map(to_katakana, forms)))
    spellings = "" if contains_kanji(headword) else _spellings(entry, sections)
    for sense in entry["senses"]:
        # a meaning after the ones that contain it
        texts = [FOREIGN.sub("", text).strip() for text in sense.get("glosses", [])]
        targets = [link["word"] for link in sense.get("form_of", []) + sense.get("alt_of", [])]
        links = [target for target in targets if not texts or _is_reference(texts[-1], target)]
        page.links.update(dict.fromkeys(links))
        if texts and not ("form_of" in sense and links) and not NAME.search(texts[-1]):
            own = next((found for text in reversed(texts) if (found := _readings(text))), readings)
            page.meanings[texts[-1], own, spellings] = None


def _is_definition(text: str, headword: str) -> bool:
    content = NOTE.sub("", text).strip("。 ")
    is_spelling = SPELLING.search(content) or ((match := LINK.match(content)) and match[2])
    return (
        content not in ("", headword)
        and contains_japanese(content)
        and not is_spelling
        and not INFLECTION.match(content)
    )


def _links(pages: dict[str, Page], headword: str) -> dict[str, None]:
    return pages[headword].links if headword in pages else {}


def _link(text: str, headword: str, pages: dict[str, Page]) -> tuple[str, bool] | None:
    """The headword that a text names, and whether this is another spelling. Otherwise it is a synonym."""
    match = LINK.match(NOTE.sub("", text))
    if not match or match[1] == headword or match[1] not in pages:
        return None
    is_reading = contains_kanji(headword) and not contains_kanji(match[1])
    return match[1], bool(match[2]) or is_reading


def _move_links(pages: dict[str, Page]) -> None:
    """Turn the definitions that only name another headword into links."""
    for headword, page in pages.items():
        named = {text: _link(text, headword, pages) for text, _, _ in page.meanings}
        has_others = any(not link and _is_definition(text, headword) for text, link in named.items())
        for meaning in list(page.meanings):
            link = named[meaning[0]]
            if link and (link[1] or not has_others):  # a synonym is a definition next to others
                page.links[link[0]] = None
                del page.meanings[meaning]
        page.links.pop(headword, None)


def finish(pages: dict[str, Page]) -> None:
    """Separate links and definitions. Drop what is neither.

    Args:
        pages: The pages by headword, which are changed.
    """
    _move_links(pages)
    for headword, page in pages.items():
        meanings: dict[tuple[str, str, str], None] = {}
        for text, readings, spellings in page.meanings:
            if _is_definition(text, headword):
                own = [part for part in _note(text) if contains_kanji(part) and headword in _links(pages, part)]
                meanings[text, readings, " ".join(own) or spellings] = None
        page.meanings = meanings


def write(pages: dict[str, Page], path: Path) -> None:
    """Write the pages to a new database.

    Args:
        pages: The pages by headword.
        path: The database. An existing file is replaced.
    """
    path.unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        for headword, page in sorted(pages.items()):
            links = [link for link in page.links if link in pages]
            conn.executemany(
                "INSERT INTO definitions VALUES (?, ?, ?, ?, ?)",
                ((headword, number, *meaning) for number, meaning in enumerate(page.meanings)),
            )
            conn.executemany("INSERT INTO links VALUES (?, ?, ?)", ((headword, *link) for link in enumerate(links)))
        conn.commit()
        conn.execute("VACUUM")


def read(source: Path) -> Iterator[dict[str, Any]]:
    """The entries of the source.

    Args:
        source: The compressed file of kaikki.org.

    Yields:
        One entry after another.
    """
    with gzip.open(source, "rt", encoding="utf-8") as file:
        yield from map(json.loads, file)


def build(entries: Iterable[dict[str, Any]], sections: dict[str, list[Section]], path: Path) -> None:
    """Create the database.

    Args:
        entries: The entries of the source.
        sections: The spellings with their definitions by headword.
        path: The database. An existing file is replaced.
    """
    pages: dict[str, Page] = {}
    for entry in entries:
        add_entry(pages, entry, sections.get(entry.get("word", ""), []))
    finish(pages)
    write(pages, path)


def main() -> int:
    """Create the shipped file from the paths in the command line. The present file is kept if the new one has problems.

    Returns:
        Exit code: 0 if the file was replaced, otherwise 1.
    """
    path = DEFINITIONS_PATH.with_suffix(".new")
    build(read(Path(sys.argv[1])), dict(kana_spellings.read(Path(sys.argv[2]))), path)
    if problems := list(data_problems(path)):
        print(*problems, f"The new file is {path}", sep="\n", file=sys.stderr)
        return 1
    path.replace(DEFINITIONS_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
