"""Images of a version and versions that were made at the same time."""

import hashlib
import sqlite3

from jl_teacher.repository.document_format import SessionDocument, StoredDocument, stored, version_id
from jl_teacher.repository.documents import read_image
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.sync_files import Incomplete, SyncFiles


def upload_images(
    conn: sqlite3.Connection, files: SyncFiles, uid: str, session: SessionDocument, is_required: bool = False
) -> None:
    """Store the images that are missing in the storage and exist here.

    Args:
        conn: The database connection.
        files: The files in the storage.
        uid: The uid of the session.
        session: The content that needs the images.
        is_required: Whether a missing image is an error.

    Raises:
        Incomplete: If `is_required` and an image does not exist here, because the session was changed in the meantime.
    """
    for sha256 in sorted(session.images() - files.images[uid]):
        data = read_image(conn, uid, sha256)
        if data is not None:
            files.write_image(uid, sha256, data)
        elif is_required:
            raise Incomplete


def merge(conn: sqlite3.Connection, files: SyncFiles, uid: str, documents: dict[str, StoredDocument]) -> str | None:
    """Join the two newest versions. The older one of them is stored as a session of its own, except a point.

    Args:
        conn: The database connection.
        files: The files in the storage.
        uid: The uid of the session.
        documents: At least two versions by id. The joined version replaces the two.

    Returns:
        The uid of the new session, None if there is none.

    Raises:
        Incomplete: If an image of the older version is missing.
    """
    order = sorted(documents, key=lambda version: (documents[version].session.updated_at, version), reverse=True)
    pair = order[:2]
    newer, older = (documents[version] for version in pair)
    content_hash = newer.session.content_hash()
    copy = None
    is_point = newer.session.kind == Kind.POINT  # only its last state counts
    if older.session.content_hash() != content_hash and not is_point:
        copy = _store_copy(conn, files, uid, pair[1], older.session)
    version = version_id(pair, content_hash)
    documents[version] = stored(newer.session, {*pair, *newer.history, *older.history})
    files.write_version(uid, version, documents[version])
    for replaced in pair:
        files.delete_version(uid, replaced)
        del documents[replaced]
    return copy


def _store_copy(
    conn: sqlite3.Connection, files: SyncFiles, uid: str, version: str, session: SessionDocument
) -> str | None:
    """Store a version as a session of its own. All devices calculate the same uid, so there is only one."""
    copy = session.model_copy(update={"uid": hashlib.sha256(f"{uid}.{version}".encode()).hexdigest()[:32]})
    if files.versions[copy.uid] or files.markers[copy.uid]:
        return None
    for sha256 in sorted(copy.images()):
        data = read_image(conn, uid, sha256)
        if data is None:
            image = files.read_image(uid, sha256)
            if image is None:
                raise Incomplete
            data = image.data
        files.write_image(copy.uid, sha256, data)
    files.write_version(copy.uid, version_id([], copy.content_hash()), stored(copy, ()))
    return copy.uid
