"""Impressions for the learning focus: add, change and practise again.

The caller commits. `current` is the impression from the same transaction, so that no other change is lost.
"""

import sqlite3

from jl_teacher.images import ImageData
from jl_teacher.repository import impressions, renders, sessions
from jl_teacher.repository.impressions import Impression, Source
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.titles import apply_title, clean_title, shorten

NOT_READ = "The photo was not read yet, so only the note can be changed."
EMPTY = "The text is empty."
MAX_TEXT_LENGTH = 2000


class ChangeError(ValueError):
    """The impression cannot be changed like this. The message is safe to show to users."""


def add_text(conn: sqlite3.Connection, text: str, source: Source, note: str) -> int:
    """Store a text as a new session, which is named after it. Returns the id of the session."""
    session_id = sessions.create_session(conn, Kind.IMPRESSION)
    impressions.add_impression(conn, session_id, source, text, note)
    apply_title(conn, session_id, shorten(text))
    return session_id


def add_photo(conn: sqlite3.Connection, image: ImageData, note: str) -> int:
    """Store a photo as a new session. It is read later. Returns the id of the session."""
    session_id = sessions.create_session(conn, Kind.IMPRESSION)
    impressions.add_impression(conn, session_id, "photo", "", note)
    renders.set_render(conn, session_id, renders.add_image(conn, session_id, image), {"status": "unread"})
    return session_id


def change(conn: sqlite3.Connection, session_id: int, current: Impression, text: str | None, note: str | None) -> None:
    """Change text or note. None keeps the present value.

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
    """Offer an unchanged impression to the learning focus again."""
    impressions.change_impression(conn, session_id, current["text"], current["note"])
    sessions.touch_session(conn, session_id)
