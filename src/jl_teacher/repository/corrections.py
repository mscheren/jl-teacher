"""The single corrected text per correction session."""

import json
import sqlite3
from typing import Literal, NotRequired, TypedDict

from jl_teacher.repository.sessions import touch_session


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
    is_rejected: NotRequired[Literal[True]]  # the learner considers it wrong


Segment = UnchangedSegment | EditSegment


class CorrectionResult(TypedDict):
    """What the UI shows for a text. The segments are in the order of the text."""

    segments: list[Segment]
    summary: str
    intended_meaning: str
    translation: NotRequired[str]  # of the corrected text


class StoredCorrection(TypedDict):
    """The learner's text with its correction."""

    text: str
    result: CorrectionResult


def add_correction(conn: sqlite3.Connection, session_id: int, text: str, result: CorrectionResult) -> bool:
    """Store a text and its correction.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        text: The text of the learner.
        result: The correction.

    Returns:
        False if the session already has one.
    """
    cursor = conn.execute(
        "INSERT INTO corrections (session_id, text, result) VALUES (?, ?, ?) ON CONFLICT (session_id) DO NOTHING",
        (session_id, text, json.dumps(result, ensure_ascii=False)),
    )
    return cursor.rowcount > 0


def set_rejected(conn: sqlite3.Connection, session_id: int, index: int, is_rejected: bool) -> bool:
    """Store whether the learner considers an edit wrong.

    Args:
        conn: The caller commits.
        session_id: The id of the session.
        index: The position in the segments.
        is_rejected: False takes it back.

    Returns:
        False if there is no such edit.
    """
    correction = get_correction(conn, session_id)
    segments = correction["result"]["segments"] if correction else []
    segment = segments[index] if index < len(segments) else None
    if correction is None or segment is None or segment["kind"] == "correct":
        return False
    segment.pop("is_rejected", None)
    if is_rejected:
        segment["is_rejected"] = True
    result = json.dumps(correction["result"], ensure_ascii=False)
    conn.execute("UPDATE corrections SET result = ? WHERE session_id = ?", (result, session_id))
    touch_session(conn, session_id)
    return True


def get_correction(conn: sqlite3.Connection, session_id: int) -> StoredCorrection | None:
    """The correction of a session.

    Args:
        conn: The database connection.
        session_id: The id of the session.

    Returns:
        The text with its correction, None if there is none.
    """
    row = conn.execute("SELECT text, result FROM corrections WHERE session_id = ?", (session_id,)).fetchone()
    return {"text": row["text"], "result": json.loads(row["result"])} if row else None
