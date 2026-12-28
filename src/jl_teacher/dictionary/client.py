"""Dictionary lookups via Jotoba's public search (data: KANJIDIC2 and JMdict of the EDRDG, CC BY-SA 4.0).

Jotoba terms of use: "Normal use by apps and scripts at a moderate pace is fine", no bulk downloads.
One request for Kanji returns at most 10 Kanji in query order. Repeated characters are returned repeatedly, an empty
query is answered with HTTP 400, and missing reading lists are omitted from the JSON.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.config import Settings
from jl_teacher.dictionary.words import WordEntry, WordResponse, best_match
from jl_teacher.kana import is_hiragana_reading, is_kanji, is_katakana_reading

logger = logging.getLogger(__name__)

SEARCH_PATH = "/api/search/kanji"
WORD_PATH = "/api/search/words"
BATCH_SIZE = 10  # Jotoba returns at most 10 Kanji per request
USER_AGENT = "Japanese learning app (local use)"


class DictionaryError(RuntimeError):
    """The dictionary could not be reached or answered unexpectedly."""


@dataclass(frozen=True)
class DictionaryEntry:
    """Validated dictionary data for one Kanji."""

    meanings: list[str]
    onyomi: list[str]
    kunyomi: list[str]


class KanjiDictionary(Protocol):
    """What the services need from a Kanji dictionary."""

    def lookup(self, chars: list[str]) -> dict[str, DictionaryEntry]:
        """Look up Kanji.

        Args:
            chars: The characters.

        Returns:
            The entries by character. Characters without an entry are missing.

        Raises:
            DictionaryError: If the dictionary does not answer.
        """


class WordDictionary(Protocol):
    """What the services need from a dictionary of words."""

    def find_word(self, spelling: str, reading: str) -> WordEntry | None:
        """Look up a word.

        Args:
            spelling: The dictionary form as it is usually written.
            reading: The reading in Kana.

        Returns:
            The entry, None if the dictionary does not contain the word.

        Raises:
            DictionaryError: If the dictionary does not answer.
        """


class Dictionary(KanjiDictionary, WordDictionary, Protocol):
    """A dictionary for Kanji and words."""


class _JotobaKanji(BaseModel):
    literal: str
    meanings: list[str] | None = None
    onyomi: list[str] | None = None
    kunyomi: list[str] | None = None


class _JotobaResponse(BaseModel):
    kanji: list[_JotobaKanji]


def _clean(values: list[str] | None) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values or [] if v.strip()))


def _entry(kanji: _JotobaKanji) -> DictionaryEntry:
    """Untrusted response data: keep only well-formed readings (on'yomi Katakana, kun'yomi Hiragana)."""
    return DictionaryEntry(
        meanings=_clean(kanji.meanings),
        onyomi=[r for r in _clean(kanji.onyomi) if is_katakana_reading(r)],
        kunyomi=[r for r in _clean(kanji.kunyomi) if is_hiragana_reading(r)],
    )


class JotobaClient:
    """Looks up words, and Kanji in batches of BATCH_SIZE, at most `settings.dictionary_max_kanji` per call."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        self._max_kanji = settings.dictionary_max_kanji
        self._client = httpx2.Client(
            base_url=settings.jotoba_base_url,
            timeout=settings.dictionary_timeout_seconds,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        )

    def lookup(self, chars: list[str]) -> dict[str, DictionaryEntry]:
        """Look up Kanji.

        Args:
            chars: The characters. Repeated ones and those that are no Kanji are ignored.

        Returns:
            The entries by character. Characters without an entry are missing.

        Raises:
            DictionaryError: If a request fails or the response is not in the expected format.
        """
        unique = list(dict.fromkeys(char for char in chars if is_kanji(char)))
        if len(unique) > self._max_kanji:
            logger.info("Looking up %d of %d Kanji (DICTIONARY_MAX_KANJI)", self._max_kanji, len(unique))
            unique = unique[: self._max_kanji]
        entries: dict[str, DictionaryEntry] = {}
        for start in range(0, len(unique), BATCH_SIZE):
            batch = unique[start : start + BATCH_SIZE]
            data = self._search(SEARCH_PATH, "".join(batch), _JotobaResponse)
            entries.update((kanji.literal, _entry(kanji)) for kanji in data.kanji if kanji.literal in batch)
        return entries

    def find_word(self, spelling: str, reading: str) -> WordEntry | None:
        """Look up a word in its dictionary form.

        Args:
            spelling: With or without Kanji, not empty.
            reading: In Kana. It selects the entry if several words have the same spelling.

        Returns:
            The entry, which can have another spelling of the same word. None if there is only an entry for other words.

        Raises:
            DictionaryError: See `lookup`.
        """
        return best_match(self._search(WORD_PATH, spelling, WordResponse), spelling, reading)

    def _search[T: BaseModel](self, path: str, query: str, response_type: type[T]) -> T:
        try:
            response = self._client.post(path, json={"query": query, "language": "English", "no_english": False})
            response.raise_for_status()
            return response_type.model_validate_json(response.content)
        except httpx2.HTTPError as exc:
            logger.warning("Jotoba request failed: %s", exc)
            raise DictionaryError("The dictionary (Jotoba) is not reachable.") from exc
        except ValidationError as exc:
            logger.warning("Unexpected Jotoba response: %s", exc)
            raise DictionaryError("The dictionary (Jotoba) returned an unexpected response.") from exc
