"""Impressions for the learning focus: add, change and practise again.

The caller commits. `current` is the impression from the same transaction, so that no other change is lost.
"""

import sqlite3
from typing import Literal, TypedDict

from jl_teacher.catalogue import Text, UserError
from jl_teacher.images import ImageData
from jl_teacher.repository import impressions, renders, sessions
from jl_teacher.repository.focus import offers
from jl_teacher.repository.impressions import Impression, Source
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.titles import apply_title, clean_title, shorten

NOT_READ = Text("impression.not_read")
EMPTY = Text("error.empty_text")
MAX_OFFERS = 3  # reports that used none of their impressions until an impression is not offered anymore
MAX_TEXT_LENGTH = 2000


class FocusState(TypedDict):
    """The use of an impression in the learning focus."""

    status: Literal["unread", "waiting", "used", "unused"]
    report: int | None  # the newest one with a point about it
    offers: int


class ChangeError(UserError):
    """The impression cannot be changed like this."""


def add_text(conn: sqlite3.Connection, text: str, source: Source, note: str) -> int:
    """Store a text as a new session, which is named after it.

    Args:
        conn: The database connection.
        text: What the learner read or heard.
        source: How it was entered.
        note: The situation in the words of the learner.

    Returns:
        The id of the session.
    """
    session_id = sessions.create_session(conn, Kind.IMPRESSION)
    impressions.add_impression(conn, session_id, source, text, note)
    apply_title(conn, session_id, shorten(text))
    return session_id


def add_photo(conn: sqlite3.Connection, image: ImageData, note: str) -> int:
    """Store a photo as a new session. It is read later.

    Args:
        conn: The database connection.
        image: The validated photo.
        note: The situation in the words of the learner.

    Returns:
        The id of the session.
    """
    session_id = sessions.create_session(conn, Kind.IMPRESSION)
    impressions.add_impression(conn, session_id, "photo", "", note)
    renders.set_render(conn, session_id, renders.add_image(conn, session_id, image), {"status": "unread"})
    return session_id


def change(conn: sqlite3.Connection, session_id: int, current: Impression, text: str | None, note: str | None) -> None:
    """Change text or note.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        current: The present content.
        text: The new text, None to keep the present one.
        note: The new note, None to keep the present one.

    Raises:
        ChangeError: If a photo was not read yet, or if nothing would be left of a text.
    """
    new_text = current["text"] if text is None else text
    new_note = current["note"] if note is None else note
    if (new_text, new_note) == (current["text"], current["note"]):
        return
    if new_text != current["text"]:
        if impressions.is_unread(conn, session_id):
            raise ChangeError(NOT_READ)
        if not new_text and current["source"] != "photo":
            raise ChangeError(EMPTY)
        if current["source"] != "photo":
            title = clean_title(shorten(new_text))
            if title:
                sessions.set_inferred_name(conn, session_id, title, is_replacing=True)
    impressions.change_impression(conn, session_id, new_text, new_note)
    sessions.touch_session(conn, session_id)


def practise_again(conn: sqlite3.Connection, session_id: int, current: Impression) -> None:
    """Offer an unchanged impression to the learning focus again.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        current: The present content.
    """
    impressions.change_impression(conn, session_id, current["text"], current["note"])
    sessions.touch_session(conn, session_id)


def focus_state(conn: sqlite3.Connection, session_id: int, impression: Impression) -> FocusState:
    """What the learning focus on this device did with the present content of an impression.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        impression: The present content.

    Returns:
        The status with the report that used the impression, if there is one.
    """
    if impressions.is_unread(conn, session_id):
        return {"status": "unread", "report": None, "offers": 0}
    reports = offers(conn, session_id, impression["revision"])
    used = next((offer["report"] for offer in reports if offer["is_used"]), None)
    if used is not None:
        return {"status": "used", "report": used, "offers": len(reports)}
    # a report with points about other impressions had no place left
    is_unusable = sum(offer["is_missed"] for offer in reports) >= MAX_OFFERS
    return {"status": "unused" if is_unusable else "waiting", "report": None, "offers": len(reports)}


def waiting_impressions(conn: sqlite3.Connection) -> list[tuple[int, int]]:
    """The impressions for the next report.

    Args:
        conn: The database connection.

    Returns:
        Session and revision of each one: the fewest offers first, then the newest.
    """
    waiting = []
    for session_id in impressions.list_impressions(conn):
        if impression := impressions.get_impression(conn, session_id):
            state = focus_state(conn, session_id, impression)
            if state["status"] == "waiting":
                waiting.append((state["offers"], session_id, impression["revision"]))
    return [(session_id, revision) for _, session_id, revision in sorted(waiting, key=lambda item: item[0])]
