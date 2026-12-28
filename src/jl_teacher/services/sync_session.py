"""Synchronization of a single session."""

import logging
import sqlite3
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from jl_teacher.db import transaction
from jl_teacher.repository.document_format import (
    DocumentError,
    NewerFormatError,
    SessionDocument,
    StoredDocument,
    stored,
    version_id,
)
from jl_teacher.repository.documents import find_session, missing_images, read_document, write_document
from jl_teacher.repository.impressions import is_unread
from jl_teacher.repository.sessions import delete_session
from jl_teacher.repository.sync_state import SyncState, drop_state, get_state, set_state
from jl_teacher.services.sync_files import Incomplete, SyncFiles
from jl_teacher.services.sync_versions import merge, upload_images

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    """What a synchronization did."""

    uploaded: int = 0
    downloaded: int = 0
    deleted: int = 0  # here or in the storage
    copies: int = 0  # sessions that were changed on two devices
    held: int = 0  # deletions that need the consent of the user
    waiting: int = 0  # sessions with a running request, an unread photo or incomplete files
    damaged: int = 0
    newer: int = 0  # sessions that need a newer version of the app
    changed: set[int] = field(default_factory=set)  # local ids of all sessions that were changed or deleted here


class SessionSync:
    """Compares a session in the database with its versions in the storage.

    Attributes:
        deletable: Sessions that may be deleted, here or in the storage.
        queue: Sessions that are still to be synchronized. A copy of a session is added to it.
    """

    def __init__(self, conn: sqlite3.Connection, files: SyncFiles, is_busy: Callable[[int], bool], result: SyncResult):
        self._conn = conn
        self._files = files
        self._is_busy = is_busy
        self._result = result
        self.deletable: set[str] = set()
        self.queue: deque[str] = deque()

    def _read(self, uid: str) -> tuple[SyncState | None, SessionDocument | None]:
        """What was synchronized last and the current content, both from the same moment."""
        with transaction(self._conn):
            session_id = find_session(self._conn, uid)
            if session_id is not None and (self._is_busy(session_id) or is_unread(self._conn, session_id)):
                raise Incomplete
            return get_state(self._conn, uid), read_document(self._conn, session_id) if session_id else None

    def is_deletion(self, uid: str) -> bool:
        """Whether a session has to be deleted.

        Args:
            uid: The uid of the session.

        Returns:
            True if the user deleted it here or on another device, and it was not changed on the other side.
        """
        try:
            state, local = self._read(uid)
        except (Incomplete, DocumentError):
            return False
        if state is None:
            return False
        if local is None:
            return self._files.versions[uid] <= {state.version}
        return (
            not self._files.versions[uid]
            and local.content_hash() == state.content_hash
            and state.version in self._files.deleted_versions(uid)
        )

    def run(self, uid: str) -> None:
        """Synchronize one session.

        Args:
            uid: The uid of the session.

        Raises:
            Incomplete: If it has to wait for the next synchronization.
            DocumentError: If it cannot be synchronized.
        """
        state, local = self._read(uid)
        seen = local.content_hash() if local else None
        # nothing in the storage has to be read if it only has the version that this device knows
        is_current = (
            state is not None
            and self._files.versions[uid] == {state.version}
            and state.version not in self._files.markers[uid]
        )
        if is_current and state and local and seen == state.content_hash:
            upload_images(self._conn, self._files, uid, local)
            return
        deleted = self._files.deleted_versions(uid)
        replaced = deleted | state.history if state else deleted
        documents = {} if is_current else self._read_versions(uid, replaced)
        if state and local is None:
            if set(documents) <= {state.version}:
                self._delete_from_storage(uid, state)
                return
            state = None  # changed on another device, so it comes back
        if local and seen:
            is_changed = state is None or seen != state.content_hash
            if state and not is_changed and not documents and state.version in deleted:
                self._delete_here(uid, seen)
                return
            if is_changed or not documents:
                self._add_local(uid, documents, state, local, deleted)
        if documents:
            self._take_over(uid, documents, seen)

    def _read_versions(self, uid: str, replaced: set[str]) -> dict[str, StoredDocument]:
        """The versions in the storage. Those in `replaced` or in the history of another one are deleted there."""
        for version in sorted(replaced & self._files.versions[uid]):
            self._files.delete_version(uid, version)
        documents = {}
        problem: Exception = Incomplete()
        for version in sorted(self._files.versions[uid]):
            try:
                if document := self._files.read_version(uid, version):
                    documents[version] = document
            except NewerFormatError:
                raise
            except DocumentError as exc:
                logger.warning("Version %s of session %s is ignored: %s", version, uid, exc)
                problem = exc
        if self._files.versions[uid] and not documents:
            raise problem
        older = set().union(*(document.history for document in documents.values()))
        for version in sorted(older & set(documents)):
            self._files.delete_version(uid, version)
            del documents[version]
        return documents

    def _add_local(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        uid: str,
        documents: dict[str, StoredDocument],
        state: SyncState | None,
        local: SessionDocument,
        deleted: set[str],
    ) -> None:
        """Add the local content to the versions in the storage, in place of the ones that it is based on."""
        seen = local.content_hash()
        equal = next((version for version in documents if documents[version].session.content_hash() == seen), None)
        if equal:
            new = SyncState(equal, seen, frozenset(documents[equal].history))
        elif state is None:
            version = version_id([], seen)
            while version in deleted:  # restored after it was deleted, for example by an import
                version = version_id([version], seen)
            new = SyncState(version, seen, frozenset())
        elif seen == state.content_hash:
            new = state
        else:
            new = SyncState(version_id([state.version], seen), seen, state.history | {state.version})
        if any(new.version in document.history for document in documents.values()):
            return
        if not equal and new.version not in deleted:
            upload_images(self._conn, self._files, uid, local, is_required=True)
            documents[new.version] = stored(local, new.history)
            self._files.write_version(uid, new.version, documents[new.version])
            self._result.uploaded += 1
        with transaction(self._conn):
            set_state(self._conn, uid, new)
        for version in sorted(new.history & self._files.versions[uid]):
            self._files.delete_version(uid, version)
            documents.pop(version, None)

    def _take_over(self, uid: str, documents: dict[str, StoredDocument], seen: str | None) -> None:
        """Use the version of the storage, but only if the local content is still the one with the hash `seen`."""
        while len(documents) > 1:
            if copy := merge(self._conn, self._files, uid, documents):
                self._result.copies += 1
                self.queue.append(copy)
        version, document = next(iter(documents.items()))
        content_hash = document.session.content_hash()
        state = SyncState(version, content_hash, frozenset(document.history))
        upload_images(self._conn, self._files, uid, document.session)
        if content_hash == seen:
            with transaction(self._conn):
                set_state(self._conn, uid, state)
            return
        images = {}
        for sha256 in sorted(missing_images(self._conn, document.session)):
            image = self._files.read_image(uid, sha256) if sha256 in self._files.images[uid] else None
            if image is None:
                raise Incomplete
            images[sha256] = image
        with transaction(self._conn):
            self._check_unchanged(uid, seen)
            session_id = write_document(self._conn, document.session, images)
            set_state(self._conn, uid, state)
        self._result.downloaded += 1
        self._result.changed.add(session_id)

    def _check_unchanged(self, uid: str, seen: str | None) -> int | None:
        """The local id of the session. Call within a transaction."""
        session_id = find_session(self._conn, uid)
        document = read_document(self._conn, session_id) if session_id is not None else None
        if (document.content_hash() if document else None) != seen or (session_id and self._is_busy(session_id)):
            raise Incomplete
        return session_id

    def _require_consent(self, uid: str) -> None:
        if uid not in self.deletable:
            raise Incomplete

    def _delete_from_storage(self, uid: str, state: SyncState) -> None:
        self._require_consent(uid)
        if state.version not in self._files.markers[uid]:
            self._files.mark_deleted(uid, state.version, state.history)
        for version in sorted(self._files.versions[uid]):
            self._files.delete_version(uid, version)
        with transaction(self._conn):
            drop_state(self._conn, uid)
        self._result.deleted += 1

    def _delete_here(self, uid: str, seen: str) -> None:
        self._require_consent(uid)
        with transaction(self._conn):
            session_id = self._check_unchanged(uid, seen)
            if session_id is None:
                return
            delete_session(self._conn, session_id)
            drop_state(self._conn, uid)
        self._result.deleted += 1
        self._result.changed.add(session_id)
