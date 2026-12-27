"""Conversion of the sessions in the database to documents and back."""

import json
import sqlite3
from collections.abc import Mapping

from pydantic import ValidationError

from jl_teacher.images import ImageData
from jl_teacher.repository.conversations import get_situation, set_situation
from jl_teacher.repository.document_format import DocumentError, MessagePart, SessionDocument
from jl_teacher.repository.renders import add_image
from jl_teacher.repository.sessions import new_session_id


def all_uids(conn: sqlite3.Connection) -> set[str]:
    """The uids of all sessions."""
    return {row["uid"] for row in conn.execute("SELECT uid FROM sessions")}


def find_session(conn: sqlite3.Connection, uid: str) -> int | None:
    """The local id of a session, None if it does not exist here."""
    row = conn.execute("SELECT id FROM sessions WHERE uid = ?", (uid,)).fetchone()
    return row["id"] if row else None


def read_document(conn: sqlite3.Connection, session_id: int) -> SessionDocument | None:
    """The content of a session, None if it does not exist.

    Raises:
        DocumentError: If the database contains something that other devices would reject.
    """
    session = conn.execute(
        "SELECT uid, kind, name, name_source, created_at, updated_at FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if session is None:
        return None
    render = conn.execute(
        "SELECT i.sha256 AS image, r.result, r.created_at FROM renders AS r JOIN images AS i ON i.id = r.image_id "
        "WHERE r.session_id = ?",
        (session_id,),
    ).fetchone()
    correction = conn.execute(
        "SELECT text, result, created_at FROM corrections WHERE session_id = ?", (session_id,)
    ).fetchone()
    lookup = conn.execute(
        "SELECT query, result, created_at FROM lookups WHERE session_id = ?", (session_id,)
    ).fetchone()
    impression = conn.execute(
        "SELECT source, text, note, revision, created_at FROM impressions WHERE session_id = ?", (session_id,)
    ).fetchone()
    try:
        return SessionDocument.model_validate(
            {
                **dict(session),
                "messages": [part for _, part in _messages(conn, session_id)],
                "render": {**dict(render), "result": json.loads(render["result"])} if render else None,
                "correction": {**dict(correction), "result": json.loads(correction["result"])} if correction else None,
                "lookup": {**dict(lookup), "result": json.loads(lookup["result"])} if lookup else None,
                "situation": get_situation(conn, session_id),
                "impression": dict(impression) if impression else None,
            }
        )
    except ValidationError as exc:
        raise DocumentError(f"Session {session_id} cannot be synchronized: {exc.errors()[0]['loc']}") from exc


def missing_images(conn: sqlite3.Connection, document: SessionDocument) -> set[str]:
    """The hashes of the images that the session in the database does not have yet."""
    rows = conn.execute(
        "SELECT i.sha256 FROM images AS i JOIN sessions AS s ON s.id = i.session_id WHERE s.uid = ?", (document.uid,)
    )
    return document.images() - {row["sha256"] for row in rows}


def read_image(conn: sqlite3.Connection, uid: str, sha256: str) -> bytes | None:
    """The content of an image of a session, None if it does not exist."""
    row = conn.execute(
        "SELECT i.data FROM images AS i JOIN sessions AS s ON s.id = i.session_id WHERE s.uid = ? AND i.sha256 = ?",
        (uid, sha256),
    ).fetchone()
    return bytes(row["data"]) if row else None


def write_document(conn: sqlite3.Connection, document: SessionDocument, images: Mapping[str, ImageData]) -> int:
    """Create the session or replace its content. Unchanged messages and images keep their local ids.

    Args:
        conn: The caller commits.
        document: The new content.
        images: The images that `missing_images()` names, by their hash.

    Returns:
        The local id of the session.

    Raises:
        DocumentError: If an image is missing, or if the session belongs to another function. The caller rolls back.
    """
    session_id = _write_session(conn, document)
    _write_messages(conn, session_id, document.messages, images)
    _write_render(conn, session_id, document, images)
    conn.execute("DELETE FROM corrections WHERE session_id = ?", (session_id,))
    if part := document.correction:
        conn.execute(
            "INSERT INTO corrections (session_id, text, result, created_at) VALUES (?, ?, ?, ?)",
            (session_id, part.text, json.dumps(part.result, ensure_ascii=False), part.created_at),
        )
    conn.execute("DELETE FROM lookups WHERE session_id = ?", (session_id,))
    if search := document.lookup:
        conn.execute(
            "INSERT INTO lookups (session_id, query, result, created_at) VALUES (?, ?, ?, ?)",
            (session_id, search.query, json.dumps(search.result, ensure_ascii=False), search.created_at),
        )
    conn.execute("DELETE FROM impressions WHERE session_id = ?", (session_id,))
    if impression := document.impression:
        conn.execute(
            "INSERT INTO impressions (session_id, source, text, note, revision, created_at) "
            "VALUES (:session, :source, :text, :note, :revision, :created_at)",
            {**impression.model_dump(), "session": session_id},
        )
    conn.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
    if situation := document.situation:
        set_situation(conn, session_id, situation.scenario, situation.learner_role, situation.partner_role)
    conn.execute(
        "DELETE FROM images WHERE session_id = ? AND id NOT IN (SELECT image_id FROM renders) "
        "AND id NOT IN (SELECT image_id FROM message_images)",
        (session_id,),
    )
    return session_id


def _write_session(conn: sqlite3.Connection, document: SessionDocument) -> int:
    values = (document.name, document.name_source, document.created_at, document.updated_at, document.uid)
    row = conn.execute("SELECT id, kind FROM sessions WHERE uid = ?", (document.uid,)).fetchone()
    if row is None:
        session_id = new_session_id(conn)
        conn.execute(
            "INSERT INTO sessions (id, kind, name, name_source, created_at, updated_at, uid) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, document.kind, *values),
        )
        return session_id
    if row["kind"] != document.kind:
        raise DocumentError(f"Session {document.uid} belongs to another function.")
    conn.execute("UPDATE sessions SET name = ?, name_source = ?, created_at = ?, updated_at = ? WHERE uid = ?", values)
    return int(row["id"])


def _messages(conn: sqlite3.Connection, session_id: int) -> list[tuple[int, MessagePart]]:
    """The messages with their local ids, oldest first."""
    images: dict[int, list[str]] = {}
    for row in conn.execute(
        "SELECT a.message_id, i.sha256 FROM message_images AS a JOIN messages AS m ON m.id = a.message_id "
        "JOIN images AS i ON i.id = a.image_id WHERE m.session_id = ? ORDER BY a.message_id, a.position",
        (session_id,),
    ):
        images.setdefault(row["message_id"], []).append(row["sha256"])
    rows = conn.execute(
        "SELECT id, role, content, created_at FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
    )
    return [
        (
            row["id"],
            MessagePart(
                role=row["role"],
                content=row["content"],
                created_at=row["created_at"],
                images=images.get(row["id"], []),
            ),
        )
        for row in rows
    ]


def _write_messages(
    conn: sqlite3.Connection, session_id: int, messages: list[MessagePart], images: Mapping[str, ImageData]
) -> None:
    """Keep the messages at the start that are equal, replace all others."""
    existing = _messages(conn, session_id)
    equal = 0
    while equal < min(len(existing), len(messages)) and existing[equal][1] == messages[equal]:
        equal += 1
    conn.executemany("DELETE FROM messages WHERE id = ?", [(message_id,) for message_id, _ in existing[equal:]])
    for message in messages[equal:]:
        message_id = conn.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session_id, message.role, message.content, message.created_at),
        ).lastrowid
        conn.executemany(
            "INSERT INTO message_images (message_id, image_id, position) VALUES (?, ?, ?)",
            [(message_id, _image(conn, session_id, sha, images), n) for n, sha in enumerate(message.images)],
        )


def _image(conn: sqlite3.Connection, session_id: int, sha256: str, images: Mapping[str, ImageData]) -> int:
    """The id of an image for a message. A render has its own row, because set_render() deletes it."""
    row = conn.execute(
        "SELECT id FROM images WHERE session_id = ? AND sha256 = ? AND id NOT IN (SELECT image_id FROM renders)",
        (session_id, sha256),
    ).fetchone()
    return int(row["id"]) if row else _add_image(conn, session_id, sha256, images)


def _add_image(conn: sqlite3.Connection, session_id: int, sha256: str, images: Mapping[str, ImageData]) -> int:
    """Store an image from `images` or a copy of the one that the session has already."""
    if image := images.get(sha256):
        return add_image(conn, session_id, image)
    cursor = conn.execute(
        "INSERT INTO images (session_id, sha256, mime, data) "
        "SELECT session_id, sha256, mime, data FROM images WHERE session_id = ? AND sha256 = ? LIMIT 1",
        (session_id, sha256),
    )
    if cursor.rowcount != 1 or cursor.lastrowid is None:
        raise DocumentError(f"The image {sha256} is missing.")
    return cursor.lastrowid


def _write_render(
    conn: sqlite3.Connection, session_id: int, document: SessionDocument, images: Mapping[str, ImageData]
) -> None:
    """Replace the render. Its image keeps its id if it is the same."""
    part = document.render
    row = conn.execute(
        "SELECT i.id FROM renders AS r JOIN images AS i ON i.id = r.image_id WHERE r.session_id = ? AND i.sha256 = ?",
        (session_id, part.image if part else None),
    ).fetchone()
    conn.execute("DELETE FROM renders WHERE session_id = ?", (session_id,))
    if part:
        image_id = row["id"] if row else _add_image(conn, session_id, part.image, images)
        conn.execute(
            "INSERT INTO renders (session_id, image_id, result, created_at) VALUES (?, ?, ?, ?)",
            (session_id, image_id, json.dumps(part.result, ensure_ascii=False), part.created_at),
        )
