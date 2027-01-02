"""Questions about the content of a session: what the model knows about it and how its answer is checked."""

import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from jl_teacher.catalogue import Text
from jl_teacher.kana import contains_foreign_letters, is_only_japanese
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import JAPANESE, LanguagePolicy
from jl_teacher.repository import corrections, lookups, renders
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.lookup import visible_entries

WRONG_LANGUAGE = Text("model.wrong_language")
LANGUAGE_CHECK_CHARS = 40  # an answer is shown as soon as its start of this length is accepted
# What the model gets of an entry
LOOKUP_FACTS = ("term", "reading", "parts_of_speech", "explanation", "definitions", "example", "is_rejected")

type Request = Callable[[], Iterator[str]]


@dataclass(frozen=True)
class Question:
    """How questions in the sessions of one function are answered.

    Attributes:
        prompt: Name of the template for the system message.
        context: Reads the values for the prompt. None: the session has no content to ask about yet.
        deliver: Sends the request and passes on the answer, after a check if there is one.
        missing: Shown to the user if there is no content yet. None: there always is one.
        with_images: Whether questions can contain images.
    """

    prompt: str
    context: Callable[[sqlite3.Connection, int, LanguagePolicy], dict[str, Any] | None]
    deliver: Callable[[Request, LanguagePolicy], Iterator[str]]
    missing: Text | None = None
    with_images: bool = False


def check_start(request: Request, accepts: Callable[[str], bool]) -> Iterator[str]:
    """Pass on a streamed answer once its start is accepted. An answer that is not accepted is requested once more.

    Args:
        request: Sends the request, once per call.
        accepts: Checks the language of a text.

    Yields:
        The answer in pieces. The first one has at least LANGUAGE_CHECK_CHARS characters, unless the answer is shorter.

    Raises:
        LLMError: If the second answer is not accepted either.
    """
    for _ in range(2):
        held: str | None = ""  # None once the answer is passed on
        for piece in request():
            if held is None:
                yield piece
                continue
            held += piece
            if len(held) >= LANGUAGE_CHECK_CHARS and accepts(held):
                yield held
                held = None
        if held is None:
            return
        if accepts(held) or not held.strip():
            yield held
            return
    raise LLMError(WRONG_LANGUAGE)


def check_all(request: Request, accepts: Callable[[str], bool]) -> Iterator[str]:
    """Pass on an answer after its last piece if all of it is accepted. Otherwise it is requested once more.

    Args:
        request: Sends the request, once per call.
        accepts: Checks the language of a text.

    Yields:
        The complete answer.

    Raises:
        LLMError: If the second answer is not accepted either.
    """
    for _ in range(2):
        text = "".join(request())
        if not text.strip() or accepts(text):
            yield text
            return
    raise LLMError(WRONG_LANGUAGE)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _kanji_context(conn: sqlite3.Connection, session_id: int, _languages: LanguagePolicy) -> dict[str, Any]:
    render = renders.get_render(conn, session_id)
    return {"recognition": _json(render["result"]) if render else None}


def _correction_context(conn: sqlite3.Connection, session_id: int, _languages: LanguagePolicy) -> dict[str, Any] | None:
    correction = corrections.get_correction(conn, session_id)
    if correction is None:
        return None
    result = correction["result"]
    context = {
        "text": correction["text"],
        "intended_meaning": result["intended_meaning"],
        "edits": [
            {
                "original": segment["before"] + segment["removed"] + segment["after"],
                "corrected": segment["before"] + segment["added"] + segment["after"],
                "kind": segment["kind"],
                "explanation": segment["explanation"],
                **({"is_rejected": True} if "is_rejected" in segment else {}),
            }
            for segment in result["segments"]
            if segment["kind"] != "correct"
        ],
        "summary": result["summary"],
    }
    return {"correction": _json(context)}


def _lookup_context(conn: sqlite3.Connection, session_id: int, languages: LanguagePolicy) -> dict[str, Any] | None:
    lookup = lookups.get_lookup(conn, session_id)
    if lookup is None:
        return None
    context = {
        "description": lookup["query"],
        "entries": [
            {key: value for key, value in entry.items() if key in LOOKUP_FACTS}
            for entry in visible_entries(lookup, languages)
        ],
    }
    return {"lookup": _json(context)}


def _is_short_answer(text: str) -> bool:
    """Whether a text consists only of Kanji, numbers or a few Japanese words, for example 駅 or 12画."""
    return len(text) < LANGUAGE_CHECK_CHARS and not contains_foreign_letters(text)


def _deliver_about_kanji(request: Request, languages: LanguagePolicy) -> Iterator[str]:
    return check_start(request, lambda text: languages.explanation.accepts(text) or _is_short_answer(text))


def _deliver_about_words(request: Request, languages: LanguagePolicy) -> Iterator[str]:
    """Check the whole answer if it has to be Japanese, because it must not contain a translation of the word."""
    if languages.explanation == JAPANESE:
        return check_all(request, is_only_japanese)
    return check_start(request, languages.explanation.accepts)


# Sessions of all other kinds take no questions
QUESTIONS: Mapping[Kind, Question] = {
    Kind.KANJI: Question(
        prompt="kanji/question",
        context=_kanji_context,
        deliver=_deliver_about_kanji,
        with_images=True,
    ),
    Kind.CORRECTION: Question(
        prompt="correction/question",
        context=_correction_context,
        deliver=lambda request, languages: check_start(request, languages.explanation.accepts),
        missing=Text("correction.missing"),
    ),
    Kind.DICTIONARY: Question(
        prompt="lookup/question",
        context=_lookup_context,
        deliver=_deliver_about_words,
        missing=Text("dictionary.missing"),
    ),
}
