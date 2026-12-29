"""What the learner did in the recent sessions, as the basis for the learning focus."""

import json
import sqlite3
from collections.abc import Collection, Iterable, Iterator
from typing import TypedDict, assert_never

from jl_teacher.kana import contains_japanese
from jl_teacher.repository.conversations import get_situation
from jl_teacher.repository.corrections import get_correction
from jl_teacher.repository.impressions import Source, get_impression
from jl_teacher.repository.lookups import get_lookup
from jl_teacher.repository.renders import get_render
from jl_teacher.repository.sessions import Kind, get_session
from jl_teacher.repository.summaries import SummaryResult, get_summary

MAX_DEFINITIONS = 3
NO_MISTAKES = "no mistakes"  # for the model, instead of the summary of a correction


class Mistake(TypedDict):
    """A corrected passage of a text or conversation. A suggestion is a passage that is correct but unnatural."""

    original: str
    corrected: str
    kind: str  # "error" or "suggestion"
    explanation: str


class WordFacts(TypedDict):
    """A word of the dictionary. Term, definitions and example are in Japanese."""

    term: str
    reading: str
    definitions: str  # the first ones
    explanation: str  # of the model, can be empty or in the language of the interface
    example: str


class ImpressionFacts(TypedDict):
    """What the learner came across."""

    source: Source
    text: str  # of a photo without text: empty
    content: str  # description of a photo, can be empty or in the language of the interface
    note: str


class SessionFacts(TypedDict):
    """The content of a session without images and answers of the model to questions."""

    session: int
    function: Kind
    name: str  # empty if the session has none
    context: str  # summary of a correction or scenario of a conversation
    texts: list[str]  # lines of an image or sentences of the learner in an open conversation, oldest first
    mistakes: list[Mistake]
    questions: list[str]  # oldest first
    word: WordFacts | None  # of a dictionary session
    impression: ImpressionFacts | None  # of an impression


def _user_messages(conn: sqlite3.Connection, session_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT content FROM messages WHERE session_id = ? AND role = 'user' ORDER BY id", (session_id,)
    )
    return [row["content"] for row in rows if row["content"].strip()]


def _mistakes(conn: sqlite3.Connection, session_id: int) -> tuple[str, list[Mistake]]:
    """Summary and mistakes of a correction. A text without mistakes counts as practice as well."""
    correction = get_correction(conn, session_id)
    if correction is None:
        return "", []
    mistakes: list[Mistake] = [
        {
            "original": segment["before"] + segment["removed"] + segment["after"],
            "corrected": segment["before"] + segment["added"] + segment["after"],
            "kind": segment["kind"],
            "explanation": segment["explanation"],
        }
        for segment in correction["result"]["segments"]
        if segment["kind"] != "correct"
    ]
    return correction["result"]["summary"] or NO_MISTAKES, mistakes


def _summary_mistakes(summary: SummaryResult) -> list[Mistake]:
    return [
        {
            "original": item["quote"],
            "corrected": item["better"],
            "kind": "suggestion" if item["category"] == "unnatural" else "error",
            "explanation": item["explanation"],
        }
        for item in summary["corrections"]
    ]


def _lines(conn: sqlite3.Connection, session_id: int) -> list[str]:
    render = get_render(conn, session_id)
    if render is None or render["result"]["status"] != "kanji":
        return []
    return ["".join(word["text"] for word in line) for line in render["result"]["lines"]]


def _word(conn: sqlite3.Connection, session_id: int) -> WordFacts | None:
    """The word that was found first."""
    lookup = get_lookup(conn, session_id)
    if lookup is None:
        return None
    entry = lookup["result"]["entries"][0]
    definitions = " ".join(entry["definitions"][:MAX_DEFINITIONS])
    return {
        "term": entry["term"],
        "reading": entry["reading"],
        "definitions": definitions,
        "explanation": entry.get("explanation", ""),
        "example": entry["example"],
    }


def _impression(conn: sqlite3.Connection, session_id: int) -> ImpressionFacts | None:
    impression, render = get_impression(conn, session_id), get_render(conn, session_id)
    if impression is None:
        return None
    content = render["result"]["content"] if render and render["result"]["status"] == "read" else ""
    return {"source": impression["source"], "text": impression["text"], "content": content, "note": impression["note"]}


def _facts(conn: sqlite3.Connection, session_id: int, kind: Kind, name: str) -> SessionFacts:
    facts: SessionFacts = {
        "session": session_id,
        "function": kind,
        "name": name,
        "context": "",
        "texts": [],
        "mistakes": [],
        "questions": [],
        "word": None,
        "impression": None,
    }
    messages = _user_messages(conn, session_id)
    match kind:
        case Kind.KANJI:
            facts["texts"], facts["questions"] = _lines(conn, session_id), messages
        case Kind.CORRECTION:
            facts["context"], facts["mistakes"] = _mistakes(conn, session_id)
            facts["questions"] = messages
        case Kind.CONVERSATION:
            situation = get_situation(conn, session_id)
            facts["context"] = situation["scenario"] if situation else ""
            if summary := get_summary(conn, session_id):
                facts["mistakes"] = _summary_mistakes(summary)  # replace the sentences that they were found in
            else:
                # Without messages in another language, which the partner did not understand
                facts["texts"] = [text for text in messages if contains_japanese(text)]
        case Kind.DICTIONARY:
            facts["word"], facts["questions"] = _word(conn, session_id), messages
        case Kind.IMPRESSION:
            facts["impression"] = _impression(conn, session_id)
        case _:
            assert_never(kind)
    return facts


def recent_facts(conn: sqlite3.Connection, since: str, kinds: Collection[Kind]) -> Iterator[SessionFacts]:
    """What the learner did in the sessions that were changed since a time.

    Args:
        conn: The database connection.
        since: The time in UTC, as in the database.
        kinds: The functions to include.

    Yields:
        The sessions with content, newest first.
    """
    rows = conn.execute(
        "SELECT id, kind, name FROM sessions WHERE updated_at >= ? AND kind IN (SELECT value FROM json_each(?)) "
        "ORDER BY updated_at DESC, id DESC",
        (since, json.dumps(sorted(kinds))),
    ).fetchall()
    for row in rows:
        facts = _facts(conn, row["id"], Kind(row["kind"]), row["name"])
        if facts["context"] or facts["texts"] or facts["mistakes"] or facts["questions"] or facts["word"]:
            yield facts


def impression_facts(conn: sqlite3.Connection, session_ids: Iterable[int]) -> Iterator[SessionFacts]:
    """The facts of these impressions in the same order.

    Args:
        conn: The database connection.
        session_ids: The sessions of the impressions.

    Yields:
        The facts. Sessions that do not exist are left out.
    """
    for session_id in session_ids:
        if session := get_session(conn, session_id):
            yield _facts(conn, session_id, Kind.IMPRESSION, session["name"])
