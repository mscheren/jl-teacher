"""Kanji spellings of the headwords in Kana in the dump of the Japanese Wiktionary.

The page あつい has one section per word, each with its spellings: 【[[熱]]い】, 【[[厚]]い】. The prepared data of
kaikki.org contains them only for some pages.
"""

import bz2
import re
from collections.abc import Iterator
from pathlib import Path

from defusedxml.ElementTree import iterparse

from jl_teacher.kana import contains_kanji, is_kana, is_kanji

JAPANESE = re.compile(r"^==\s*(?:\{\{(?:L\|)?ja\}\}|日本語)\s*==\s*$")
HEADING = re.compile(r"^(={2,})[^=]")
DEFINITION = re.compile(r"^#+([^#*:].*)")  # not an example
BRACKETS = re.compile(r"【(.+?)】")
KANA_END = re.compile(r"[ぁ-ゖァ-ヺー]*$")
OPTIONAL = re.compile(r"[(（]([ぁ-ゖァ-ヺー]+)[)）]")  # 暮（ら）す stands for 暮らす and 暮す
SEPARATORS = re.compile(r"[、,，・/／;；:：()（）「」【】]+")
MARKUP = (
    (re.compile(r"\{\{おくりがな2?\|([^|{}]*)\|[^|{}]*\|([^|{}]*)[^{}]*\}\}"), r"\1\2"),
    (re.compile(r"\{\{(?:ふりがな|ruby|jachar|l\|ja)\|([^|{}]*)[^{}]*\}\}"), r"\1"),
    (re.compile(r"\{\{[^{}]*\}\}"), ""),
    (re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]"), r"\1"),
    (re.compile(r"<ref.*?(?:/>|</ref>)|<[^>]*>|'{2,}"), ""),
)
type Section = tuple[list[str], set[str]]  # spellings and definitions, see `plain`


def plain(text: str) -> str:
    """The Japanese characters of a definition, to compare it between the sources.

    Args:
        text: The definition.

    Returns:
        The characters without a note at the start.
    """
    text = re.sub(r"^[（(【][^（()）【】]*[)）】]", "", text.strip())
    return "".join(char for char in text if is_kana(char) or is_kanji(char))


def _without_markup(text: str) -> str:
    for pattern, replacement in MARKUP:
        text = pattern.sub(replacement, text)
    return text


def split_spellings(text: str, headword: str) -> list[str]:
    """The Kanji spellings in a text. A comment does not end like the headword.

    A space can separate two spellings or the parts of one, so both are returned.

    Args:
        text: The content of brackets, or a form from kaikki.org.
        headword: The headword in Kana.

    Returns:
        The spellings.
    """
    texts = dict.fromkeys((OPTIONAL.sub(r"\1", text), OPTIONAL.sub("", text)))
    parts = [part for text in texts for part in SEPARATORS.split(text)]
    found = dict.fromkeys(spelling for part in parts for spelling in ("".join(part.split()), *part.split()))
    return [part for part in found if contains_kanji(part) and headword.endswith(KANA_END.findall(part)[0])]


def _spellings(line: str, headword: str) -> list[str]:
    """The spellings in the brackets of a line."""
    texts = BRACKETS.findall(_without_markup(line))
    return [spelling for text in texts for spelling in split_spellings(text, headword)]


def sections(text: str, headword: str) -> list[Section]:
    """The sections of a page that name spellings.

    Args:
        text: The wikitext of the page.
        headword: The headword in Kana.

    Returns:
        The sections in the order of the page.
    """
    result: list[Section] = []
    is_japanese = False
    for line in text.splitlines():
        if HEADING.match(line):
            is_japanese = bool(JAPANESE.match(line)) if line[2] != "=" else is_japanese
            result.append(([], set()))
        elif is_japanese and result:
            spellings, definitions = result[-1]
            if match := DEFINITION.match(line):
                definitions.add(plain(_without_markup(match[1])))
            elif not line.startswith(("#", "*")):
                spellings += _spellings(line, headword)
    return [section for section in result if section[0]]


def read(dump: Path) -> Iterator[tuple[str, list[Section]]]:
    """The headwords in Kana with the sections that name spellings.

    Args:
        dump: The compressed dump of the Wiktionary.

    Yields:
        A headword with its sections.
    """
    title = ""
    with bz2.open(dump) as file:
        for _, element in iterparse(file):
            tag = element.tag.rsplit("}", 1)[-1]
            if tag == "title":
                title = element.text or ""
            elif (
                tag == "text" and title and all(map(is_kana, title)) and (found := sections(element.text or "", title))
            ):
                yield title, found
            elif tag == "page":
                element.clear()
