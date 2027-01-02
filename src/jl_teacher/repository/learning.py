"""What the learner did in the recent sessions, as the basis for the learning focus."""

import json
import sqlite3
from collections.abc import Collection, Iterable, Iterator, Sequence
from typing import Literal, TypedDict, assert_never

from jl_teacher.kana import contains_japanese, spoken_form
from jl_teacher.repository.conversations import get_situation
from jl_teacher.repository.corrections import get_correction
from jl_teacher.repository.impressions import Source, get_impression
from jl_teacher.repository.lookups import best_entry, get_lookup
from jl_teacher.repository.messages import (
    AskedHelp,
    Message,
    is_only_misheard,
    is_suggested,
    learner_turns,
    list_messages,
)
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


type Usage = Literal["unchanged", "changed", "not used", ""]  # empty if unknown and for a line of the partner


class HelpFacts(TypedDict):
    """What the learner asked the Answer Assistant: how to say something, or what the partner meant."""

    wish: str  # what the learner wanted to say, in any language, empty if it was about the partner
    suggested: str  # the sentence that was used, otherwise the first one
    use: Usage
    not_understood: str  # line of the partner


class SessionFacts(TypedDict):
    """The content of a session without images and answers of the model to questions."""

    session: int
    function: Kind
    name: str  # empty if the session has none
    context: str  # summary of a correction or scenario of a conversation
    texts: list[str]  # lines of an image or sentences of the learner in an open conversation, oldest first
    mistakes: list[Mistake]
    helps: list[HelpFacts]  # of a conversation, oldest first
    questions: list[str]  # oldest first
    word: WordFacts | None  # of a dictionary session
    impression: ImpressionFacts | None  # of an impression


def _user_messages(conn: sqlite3.Connection, session_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT content FROM messages WHERE session_id = ? AND role = 'user' ORDER BY id", (session_id,)
    )
    return [row["content"] for row in rows if row["content"].strip()]


def _mistakes(conn: sqlite3.Connection, session_id: int) -> tuple[str, list[Mistake]]:
    """Summary and mistakes of a correction. A text without mistakes counts as practice as well.

    The summary is left out if the learner rejected an edit, because it can describe it.
    """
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
        if segment["kind"] != "correct" and "is_rejected" not in segment
    ]
    if any("is_rejected" in segment for segment in correction["result"]["segments"]):
        return "" if mistakes else NO_MISTAKES, mistakes
    return correction["result"]["summary"] or NO_MISTAKES, mistakes


def _summary_mistakes(summary: SummaryResult, history: Sequence[Message]) -> list[Mistake]:
    return [
        {
            "original": item["quote"],
            "corrected": item["better"],
            "kind": "suggestion" if item["category"] == "unnatural" else "error",
            "explanation": item["explanation"],
        }
        for item in summary["corrections"]
        if "is_rejected" not in item and not is_only_misheard(item["quote"], history)
    ]


def _wish(asked: AskedHelp, text: str) -> HelpFacts:
    """A description of the learner and what became of the suggestions in the text that followed."""
    said, suggested = spoken_form(text), asked["suggestions"][asked["chosen"] or 0]
    use: Usage = "not used"
    if used := [sentence for sentence in asked["suggestions"] if (spoken := spoken_form(sentence)) and spoken in said]:
        suggested, use = max(used, key=len), "unchanged"  # another one can be a part of it
    elif asked["chosen"] is not None:
        use = "changed"
    return {"wish": asked["wish"], "suggested": suggested, "use": use, "not_understood": ""}


def _helps(history: Sequence[Message]) -> list[HelpFacts]:
    """The helps that show a gap. Ideas do not."""
    helps: list[HelpFacts] = []
    for message, partner, _ in learner_turns(history):
        asked = (message["help"] or {}).get("asked")
        if not asked:
            continue
        if asked["kind"] == "describe":
            wish = _wish(asked, message["content"])
            helps.append({**wish, "use": ""} if message["is_misheard"] else wish)
        elif asked["kind"] == "not_understood" and partner:
            helps.append({"wish": "", "suggested": "", "use": "", "not_understood": partner["content"]})
    return helps


def _own_texts(history: Sequence[Message]) -> list[str]:
    """What the learner said without a suggestion. Messages in another language were not understood by the partner."""
    return [
        turn.message["content"]
        for turn in learner_turns(history)
        if contains_japanese(turn.message["content"]) and not turn.message["is_misheard"] and not is_suggested(turn)
    ]


def _lines(conn: sqlite3.Connection, session_id: int) -> list[str]:
    render = get_render(conn, session_id)
    if render is None or render["result"]["status"] != "kanji":
        return []
    return ["".join(word["text"] for word in line) for line in render["result"]["lines"]]


def _word(conn: sqlite3.Connection, session_id: int) -> WordFacts | None:
    """The best word that was found."""
    lookup = get_lookup(conn, session_id)
    entry = best_entry(lookup["result"]) if lookup else None
    if entry is None:
        return None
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
        "helps": [],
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
            history = list_messages(conn, session_id)
            facts["helps"] = _helps(history)
            if summary := get_summary(conn, session_id):
                facts["mistakes"] = _summary_mistakes(summary, history)  # replace the sentences that they were found in
            else:
                facts["texts"] = _own_texts(history)
        case Kind.DICTIONARY:
            facts["word"], facts["questions"] = _word(conn, session_id), messages
        case Kind.IMPRESSION:
            facts["impression"] = _impression(conn, session_id)
        case Kind.POINT:
            pass  # is no content to learn from
        case _:
            assert_never(kind)
    return facts


def _has_rejected(conn: sqlite3.Connection, session_id: int) -> bool:
    """Whether the learner marked something that the learning focus would use as wrong or misheard."""
    correction, summary = get_correction(conn, session_id), get_summary(conn, session_id)
    lookup, history = get_lookup(conn, session_id), list_messages(conn, session_id)
    if summary:  # replaces the messages
        return any("is_rejected" in item or is_only_misheard(item["quote"], history) for item in summary["corrections"])
    items = [
        *(correction["result"]["segments"] if correction else []),
        *(lookup["result"]["entries"] if lookup else []),
    ]
    return any("is_rejected" in item for item in items) or any(message["is_misheard"] for message in history)


def has_only_rejected(conn: sqlite3.Connection, session_id: int) -> bool:
    """Whether the learner rejected everything in a session that the learning focus could be about.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        False also if the session does not exist or nothing was rejected.
    """
    session = get_session(conn, session_id)
    if session is None or not _has_rejected(conn, session_id):
        return False
    facts = _facts(conn, session_id, Kind(session["kind"]), session["name"])
    return not any(facts[name] for name in ("texts", "mistakes", "helps", "questions", "word"))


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
        if any(facts[name] for name in ("context", "texts", "mistakes", "helps", "questions", "word")):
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
