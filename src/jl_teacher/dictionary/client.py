"""Kanji dictionary lookups via Jotoba's public kanji search (data: KANJIDIC2 of the EDRDG, CC BY-SA 4.0).

Jotoba terms of use: "Normal use by apps and scripts at a moderate pace is fine", no bulk downloads.
Behaviour verified on 2026-12-21: one request returns at most 10 Kanji in query order, repeated characters are
returned repeatedly, an empty query is answered with HTTP 400, missing reading lists are omitted from the JSON.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.config import Settings
from jl_teacher.kana import is_hiragana_reading, is_kanji, is_katakana_reading

logger = logging.getLogger(__name__)

SEARCH_PATH = "/api/search/kanji"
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
        """Entries for the Kanji in `chars`; characters without an entry are missing from the result."""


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
    """Looks up Kanji in batches of BATCH_SIZE, at most `settings.dictionary_max_kanji` per call."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None):
        self._max_kanji = settings.dictionary_max_kanji
        self._client = httpx2.Client(
            base_url=settings.jotoba_base_url,
            timeout=settings.dictionary_timeout_seconds,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        )

    def lookup(self, chars: list[str]) -> dict[str, DictionaryEntry]:
        """Look up the distinct Kanji in `chars` (other characters are ignored).

        Raises:
            DictionaryError: If a request fails or the response is not in the expected format.
        """
        unique = list(dict.fromkeys(char for char in chars if is_kanji(char)))
        if len(unique) > self._max_kanji:
            logger.info("Looking up %d of %d Kanji (DICTIONARY_MAX_KANJI)", self._max_kanji, len(unique))
            unique = unique[: self._max_kanji]
        entries: dict[str, DictionaryEntry] = {}
        for start in range(0, len(unique), BATCH_SIZE):
            entries.update(self._search(unique[start : start + BATCH_SIZE]))
        return entries

    def _search(self, batch: list[str]) -> dict[str, DictionaryEntry]:
        try:
            response = self._client.post(
                SEARCH_PATH, json={"query": "".join(batch), "language": "English", "no_english": False}
            )
            response.raise_for_status()
            data = _JotobaResponse.model_validate_json(response.content)
        except httpx2.HTTPError as exc:
            logger.warning("Jotoba request failed: %s", exc)
            raise DictionaryError("The Kanji dictionary (Jotoba) is not reachable.") from exc
        except ValidationError as exc:
            logger.warning("Unexpected Jotoba response: %s", exc)
            raise DictionaryError("The Kanji dictionary (Jotoba) returned an unexpected response.") from exc
        return {kanji.literal: _entry(kanji) for kanji in data.kanji if kanji.literal in batch}
