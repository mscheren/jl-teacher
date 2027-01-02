"""Search for a word by its description. The model finds the word, dictionaries confirm and define it."""

import logging
import sqlite3
from dataclasses import dataclass, replace
from typing import Literal

from jl_teacher.catalogue import Text, UserError
from jl_teacher.dictionary.client import DictionaryError, WordDictionary
from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.dictionary.words import WordEntry
from jl_teacher.kana import contains_foreign_words, contains_japanese, is_kana, is_only_japanese
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import JAPANESE, LanguagePolicy
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.lookup import ExplainedLookup, ExplainedWord, Lookup, TranslatedLookup, TranslatedWord, Word
from jl_teacher.repository import lookups, sessions
from jl_teacher.repository.lookups import LookupEntry, LookupResult, StoredLookup
from jl_teacher.services.level_check import kanji_problem, usable_translation
from jl_teacher.services.titles import apply_title, shorten

logger = logging.getLogger(__name__)

SEARCH = Task(prompt="lookup/search", function="chat", schema=Lookup, retry="lookup/retry")
MAX_PROBLEMS = 3  # see _level_problems
NOT_FOUND = Text("dictionary.not_found")
UNUSABLE = Text("dictionary.not_usable")
PROBLEM = (
    "the first entry needs a Japanese term, its reading in Kana, and a definition only in Japanese, "
    "without words in Latin letters."
)


class NotFoundError(UserError):
    """No word fits the description."""


@dataclass(frozen=True)
class Dictionaries:
    """`words` confirms a word, `definitions` explains it."""

    words: WordDictionary
    definitions: DefinitionDictionary


class _Check:
    """Looks up the words of one search. After a failure the online dictionary is not asked again."""

    def __init__(self, words: WordDictionary):
        self._words = words
        self._is_reachable = True

    def run(self, term: str, reading: str) -> tuple[Literal["found", "missing", "unreachable"], WordEntry | None]:
        """Look up a word of the model.

        Args:
            term: The dictionary form as it is usually written.
            reading: The reading in Kana.

        Returns:
            The status and the entry, None if there is none. After a failure no further word is looked up.
        """
        if self._is_reachable:
            try:
                word = self._words.find_word(term, reading)
                return ("found" if word else "missing"), word
            except DictionaryError as exc:
                logger.warning("The words are not checked: %s", exc)
                self._is_reachable = False
        return "unreachable", None


def _is_reading(text: str) -> bool:
    return bool(text) and all(is_kana(char) or char.isspace() for char in text)


def _add_help(entry: LookupEntry, word: Word, languages: LanguagePolicy) -> None:
    """Add the usable explanation and translation of the model."""
    if isinstance(word, ExplainedWord):
        explanation, language = word.explanation.strip(), languages.explanation
        # A short Japanese text is accepted as a quote, but it is no explanation in another language
        is_wrong = contains_foreign_words if language == JAPANESE else is_only_japanese
        if language.accepts(explanation) and not is_wrong(explanation):
            entry["explanation"] = explanation
    if isinstance(word, TranslatedWord) and entry["example"]:
        if translation := usable_translation(languages, word.example_translation):
            entry["example_translation"] = translation


def _entry(word: Word, check: _Check, definitions: DefinitionDictionary) -> LookupEntry | None:
    """The entry for a word of the model. None if it is not usable, for example without a Japanese definition."""
    term, reading, definition = word.term.strip(), word.reading.strip(), word.definition.strip()
    if not contains_japanese(term) or contains_foreign_words(term) or not _is_reading(reading):
        return None
    status, found = check.run(term, reading)
    reading = found.reading if found else reading
    explained = definitions.find([term, found.spelling] if found else [term], reading)
    if explained is None and not is_only_japanese(definition):
        return None
    return {
        "term": term,
        "reading": reading,
        "parts_of_speech": found.parts_of_speech if found else [],
        "definitions": explained.meanings if explained else [definition],
        "source": "wiktionary" if explained else "model",
        "page": explained.headword if explained else "",
        "check": status,
        "example": word.example.strip() if is_only_japanese(word.example) else "",
    }


def _entries(
    answer: Lookup, check: _Check, definitions: DefinitionDictionary, assistant: Assistant
) -> tuple[list[LookupEntry], bool]:
    """The usable entries of an answer without repetitions, and whether the best one is among them."""
    words = answer.entries[: assistant.level.max_words]
    entries = [_entry(word, check, definitions) for word in words]
    usable: dict[tuple[str, str], LookupEntry] = {}
    for word, entry in zip(words, entries, strict=True):
        if entry:
            _add_help(entry, word, assistant.languages)
            usable.setdefault((entry["term"], entry["reading"]), entry)
    return list(usable.values()), bool(entries) and entries[0] is not None


def _level_problems(assistant: Assistant, entries: list[LookupEntry], query: str) -> list[str]:
    """What is missing for the level, or cannot be read. The definitions of the dictionary cannot be changed."""
    languages, problems = assistant.languages, []
    if assistant.level.explains_words and any("explanation" not in entry for entry in entries):
        problems.append(f"every entry needs an explanation in {languages.explanation.name}.")
    if languages.translation and any(entry["example"] and "example_translation" not in entry for entry in entries):
        problems.append(f"example_translation must be written in {languages.translation.name}.")
    seen = query + "".join(entry["term"] for entry in entries)
    japanese = [entry["example"] for entry in entries]
    japanese += [text for entry in entries if entry["source"] == "model" for text in entry["definitions"]]
    explanations = [entry.get("explanation", "") for entry in entries]
    unreadable = kanji_problem(assistant.level, japanese, seen) or kanji_problem(
        assistant.level, explanations, seen, languages.explanation
    )
    return [*problems, unreadable] if unreadable else problems


def visible_entries(lookup: StoredLookup, languages: LanguagePolicy) -> list[LookupEntry]:
    """The entries without stored help in another language if explanations are Japanese.

    Args:
        lookup: The search.
        languages: The languages for the learner.

    Returns:
        New entries.
    """
    entries = [entry.copy() for entry in lookup["result"]["entries"]]
    if languages.explanation == JAPANESE:
        for entry in entries:
            entry.pop("example_translation", None)
            if not is_only_japanese(entry.get("explanation", "")):
                entry.pop("explanation", None)
    return entries


def _task(assistant: Assistant) -> Task[Lookup]:
    """The request with the help that the level needs."""
    schema: type[Lookup] = Lookup
    if assistant.level.explains_words:
        schema = TranslatedLookup if assistant.languages.translation else ExplainedLookup
    return replace(SEARCH, schema=schema)


def look_up(assistant: Assistant, dictionaries: Dictionaries, query: str) -> LookupResult:
    """Find the words that fit a description. If the best one is not usable, the model is asked once more.

    Args:
        assistant: Sends the requests.
        dictionaries: Confirm and explain the words.
        query: The description in any language, see `clean_text`.

    Returns:
        The usable entries, the best one first.

    Raises:
        NotFoundError: If the description is not understandable.
        LLMError: If the request to the model fails or both answers contain no usable word.
    """
    check = _Check(dictionaries.words)

    def _review(answer: Lookup) -> Review[list[LookupEntry]]:
        entries, is_complete = _entries(answer, check, dictionaries.definitions, assistant)
        if not entries:
            return Review(None, PROBLEM, -MAX_PROBLEMS)
        problems = _level_problems(assistant, entries, query)
        # The best word counts more than all problems with the level
        score = (MAX_PROBLEMS + 1) * is_complete - len(problems)
        return Review(entries, " ".join([*([] if is_complete else [PROBLEM]), *problems]) or None, score)

    messages = [user(query)]
    task = _task(assistant)
    answer = assistant.ask(task, messages)
    if not answer.is_understood:
        raise NotFoundError(NOT_FOUND)
    entries = assistant.checked(task, messages, answer, _review)
    if entries is None:
        raise LLMError(UNUSABLE)
    return {"entries": entries}


def reject_entry(conn: sqlite3.Connection, session_id: int, index: int, is_rejected: bool) -> bool:
    """Store whether the learner considers an entry the wrong word. The name of the session follows the best word.

    Args:
        conn: The caller commits.
        session_id: The id of the session.
        index: The position in the entries.
        is_rejected: False takes it back.

    Returns:
        False if there is no such entry.
    """
    result = lookups.set_rejected(conn, session_id, index, is_rejected)
    if result is None:
        return False
    if best := lookups.best_entry(result):
        sessions.set_inferred_name(conn, session_id, shorten(best["term"]), is_replacing=True)
    return True


def set_session_lookup(conn: sqlite3.Connection, session_id: int, query: str, result: LookupResult) -> bool:
    """Store the result of a search and name the session after the best word. The caller commits.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        query: The description of the learner.
        result: The words that were found.

    Returns:
        False if the session got another search in the meantime, which is kept.
    """
    if not lookups.add_lookup(conn, session_id, query, result):
        return False
    apply_title(conn, session_id, shorten(result["entries"][0]["term"]))
    sessions.touch_session(conn, session_id)
    return True
