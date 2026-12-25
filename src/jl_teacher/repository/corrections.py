"""The single corrected text per correction session."""

import json
import sqlite3
from typing import Literal, TypedDict


class UnchangedSegment(TypedDict):
    """A part of the learner's text without edits."""

    kind: Literal["correct"]
    text: str


class EditParts(TypedDict):
    """An edit: the learner's phrase is before + removed + after, the correction before + added + after."""

    before: str
    removed: str
    added: str
    after: str


class EditSegment(EditParts):
    """An edited part of the learner's text."""

    kind: Literal["error", "suggestion"]
    explanation: str


Segment = UnchangedSegment | EditSegment


class CorrectionResult(TypedDict):
    """What the UI shows for a text. The segments are in the order of the text."""

    segments: list[Segment]
    summary: str
    intended_meaning: str


class StoredCorrection(TypedDict):
    """The learner's text with its correction."""

    text: str
    result: CorrectionResult


def add_correction(conn: sqlite3.Connection, session_id: int, text: str, result: CorrectionResult) -> bool:
    """Store the text and its correction. Returns False if the session already has one."""
    cursor = conn.execute(
        "INSERT INTO corrections (session_id, text, result) VALUES (?, ?, ?) ON CONFLICT (session_id) DO NOTHING",
        (session_id, text, json.dumps(result, ensure_ascii=False)),
    )
    return cursor.rowcount > 0


def get_correction(conn: sqlite3.Connection, session_id: int) -> StoredCorrection | None:
    """The correction of the session, or None."""
    row = conn.execute("SELECT text, result FROM corrections WHERE session_id = ?", (session_id,)).fetchone()
    return {"text": row["text"], "result": json.loads(row["result"])} if row else None
