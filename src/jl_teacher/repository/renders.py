"""Images and the single render per session."""

import json
import sqlite3
from typing import Literal, NotRequired, TypedDict

from jl_teacher.images import ImageData


class Word(TypedDict):
    """A word or punctuation mark of the image. The reading is Katakana, empty for punctuation."""

    text: str
    reading: str


class KanjiDetails(TypedDict):
    """Hover data of a Kanji."""

    meanings: list[str]
    onyomi: list[str]
    kunyomi: list[str]
    nanori: list[str]
    source: NotRequired[Literal["dictionary", "model"]]  # set by services/kanji_info.py


class KanjiResult(TypedDict):
    """An image with Kanji."""

    status: Literal["kanji"]
    title: str  # the start of the transcribed text
    lines: list[list[Word]]
    kanji: dict[str, KanjiDetails]


class NoKanjiResult(TypedDict):
    """An image without Kanji."""

    status: Literal["no_kanji"]
    message: str
    title: str  # the model's description of the image


class UnreadPhoto(TypedDict):
    """The photo of an impression before the model has read it."""

    status: Literal["unread"]


class ReadPhoto(TypedDict):
    """The photo of an impression. Its text is part of the impression, because the user can change it."""

    status: Literal["read"]
    content: str  # what the photo shows, one sentence in Japanese, can be empty


RenderResult = KanjiResult | NoKanjiResult
PhotoResult = UnreadPhoto | ReadPhoto


class Render(TypedDict):
    """The render of a session: the image and what was recognized on it."""

    image_id: int
    sha256: str
    result: RenderResult | PhotoResult


def add_image(conn: sqlite3.Connection, session_id: int, image: ImageData) -> int:
    """Store an image for a session and return its id."""
    cursor = conn.execute(
        "INSERT INTO images (session_id, sha256, mime, data) VALUES (?, ?, ?, ?)",
        (session_id, image.sha256, image.mime, image.data),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("INSERT into images returned no id")
    return cursor.lastrowid


def get_image(conn: sqlite3.Connection, session_id: int, image_id: int) -> ImageData | None:
    """An image of the given session, or None (also when it belongs to another session)."""
    row = conn.execute(
        "SELECT data, mime FROM images WHERE id = ? AND session_id = ?", (image_id, session_id)
    ).fetchone()
    return ImageData(data=bytes(row["data"]), mime=row["mime"]) if row else None


def get_render(conn: sqlite3.Connection, session_id: int) -> Render | None:
    """The render of the session, or None."""
    row = conn.execute(
        "SELECT r.image_id, i.sha256, r.result FROM renders r JOIN images i ON i.id = r.image_id "
        "WHERE r.session_id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return {"image_id": row["image_id"], "sha256": row["sha256"], "result": json.loads(row["result"])}


def set_render(conn: sqlite3.Connection, session_id: int, image_id: int, result: RenderResult | PhotoResult) -> None:
    """Create or replace the single render of the session. The image of a replaced render is deleted."""
    previous = get_render(conn, session_id)
    conn.execute(
        "INSERT INTO renders (session_id, image_id, result) VALUES (?, ?, ?) "
        "ON CONFLICT (session_id) DO UPDATE SET image_id = excluded.image_id, result = excluded.result, "
        "created_at = CURRENT_TIMESTAMP",
        (session_id, image_id, json.dumps(result, ensure_ascii=False)),
    )
    if previous and previous["image_id"] != image_id:
        conn.execute("DELETE FROM images WHERE id = ?", (previous["image_id"],))
