"""The single search per dictionary session: what the learner described and the words that were found."""

import json
import sqlite3
from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import Field

from jl_teacher.repository.sessions import touch_session


class LookupEntry(TypedDict):
    """A word in the dictionary form. Everything except the help for the learner is in Japanese."""

    term: str
    reading: str
    parts_of_speech: list[str]  # empty if they are not known
    definitions: Annotated[list[str], Field(min_length=1)]
    source: Literal["wiktionary", "model"]  # of the definitions
    page: str  # headword of the page in the Wiktionary, empty for the source "model"
    check: Literal["found", "missing", "unreachable"]  # in the online dictionary
    example: str  # sentence by the model, can be empty
    explanation: NotRequired[str]  # by the model, in addition to the definitions
    example_translation: NotRequired[str]
    is_rejected: NotRequired[Literal[True]]  # the learner considers it the wrong word


class LookupResult(TypedDict):
    """The words that fit the description, the best one first."""

    entries: Annotated[list[LookupEntry], Field(min_length=1)]


class StoredLookup(TypedDict):
    """The description with the result."""

    query: str
    result: LookupResult


def add_lookup(conn: sqlite3.Connection, session_id: int, query: str, result: LookupResult) -> bool:
    """Store a description and its result.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        query: The description of the learner.
        result: The words that were found.

    Returns:
        False if the session already has one.
    """
    cursor = conn.execute(
        "INSERT INTO lookups (session_id, query, result) VALUES (?, ?, ?) ON CONFLICT (session_id) DO NOTHING",
        (session_id, query, json.dumps(result, ensure_ascii=False)),
    )
    return cursor.rowcount > 0


def best_entry(result: LookupResult) -> LookupEntry | None:
    """The first word that the learner did not reject.

    Args:
        result: The words that were found.

    Returns:
        The entry, None if all are rejected.
    """
    return next((entry for entry in result["entries"] if "is_rejected" not in entry), None)


def set_rejected(conn: sqlite3.Connection, session_id: int, index: int, is_rejected: bool) -> LookupResult | None:
    """Store whether the learner considers an entry the wrong word.

    Args:
        conn: The caller commits.
        session_id: The id of the session.
        index: The position in the entries.
        is_rejected: False takes it back.

    Returns:
        The changed result, None if there is no such entry.
    """
    lookup = get_lookup(conn, session_id)
    if lookup is None or index >= len(lookup["result"]["entries"]):
        return None
    entry = lookup["result"]["entries"][index]
    entry.pop("is_rejected", None)
    if is_rejected:
        entry["is_rejected"] = True
    result = json.dumps(lookup["result"], ensure_ascii=False)
    conn.execute("UPDATE lookups SET result = ? WHERE session_id = ?", (result, session_id))
    touch_session(conn, session_id)
    return lookup["result"]


def get_lookup(conn: sqlite3.Connection, session_id: int) -> StoredLookup | None:
    """The search of a session.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        The description with its result, None if there is none.
    """
    row = conn.execute("SELECT query, result FROM lookups WHERE session_id = ?", (session_id,)).fetchone()
    return {"query": row["query"], "result": json.loads(row["result"])} if row else None
