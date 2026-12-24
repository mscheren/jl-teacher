"""Images and the single render per session."""

import json
import sqlite3
from typing import Any

from jl_teacher.images import ImageData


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


def get_render(conn: sqlite3.Connection, session_id: int) -> dict[str, Any] | None:
    """The render of the session as `{"image_id": int, "sha256": str, "result": dict}`, or None."""
    row = conn.execute(
        "SELECT r.image_id, i.sha256, r.result FROM renders r JOIN images i ON i.id = r.image_id "
        "WHERE r.session_id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return {"image_id": row["image_id"], "sha256": row["sha256"], "result": json.loads(row["result"])}


def set_render(conn: sqlite3.Connection, session_id: int, image_id: int, result: dict[str, Any]) -> None:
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
