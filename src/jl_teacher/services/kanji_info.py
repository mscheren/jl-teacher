"""Hover-box data: dictionary entries (Jotoba) first, the model's entries only as a fallback.

Every Kanji entry in a render result carries a `source`:
    "dictionary"  meanings, on'yomi and kun'yomi from Jotoba (KANJIDIC2); Jotoba has no nanori
    "model"       Gemini's entry, used if Jotoba has no entry or could not be reached
"""

import logging
from typing import Any

from jl_teacher.dictionary.client import DictionaryError, KanjiDictionary
from jl_teacher.kana import is_kanji

logger = logging.getLogger(__name__)

SOURCE_DICTIONARY = "dictionary"
SOURCE_MODEL = "model"


def _kanji_in_order(result: dict[str, Any]) -> list[str]:
    text = "".join(segment["text"] for line in result["lines"] for segment in line)
    return list(dict.fromkeys(char for char in text if is_kanji(char)))


def add_dictionary_data(result: dict[str, Any], dictionary: KanjiDictionary) -> dict[str, Any]:
    """Replace the model's Kanji entries with dictionary entries where available.

    A dictionary failure never fails the render: it is logged, and all entries keep the model's data.

    Args:
        result: A normalised render result (see services/recognition.py).
        dictionary: The Kanji dictionary.

    Returns:
        The result with `kanji` ordered by first appearance in the text and a `source` per entry.
    """
    if result["status"] != "kanji":
        return result
    chars = _kanji_in_order(result)
    try:
        entries = dictionary.lookup(chars)
    except DictionaryError as exc:
        logger.warning("Using the model's Kanji data for all %d Kanji: %s", len(chars), exc)
        entries = {}
    kanji: dict[str, dict[str, Any]] = {}
    for char in chars:
        entry = entries.get(char)
        if entry is not None:
            kanji[char] = {
                "meanings": entry.meanings,
                "onyomi": entry.onyomi,
                "kunyomi": entry.kunyomi,
                "nanori": [],
                "source": SOURCE_DICTIONARY,
            }
        elif char in result["kanji"]:
            kanji[char] = {**result["kanji"][char], "source": SOURCE_MODEL}
    fallback = [char for char in chars if kanji.get(char, {}).get("source") != SOURCE_DICTIONARY]
    if fallback:
        logger.info("No dictionary entry for %d Kanji: %s", len(fallback), "".join(fallback))
    return {**result, "kanji": kanji}
