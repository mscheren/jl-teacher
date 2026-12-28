"""The files of the synchronized sessions in a storage. Their names alone show the state.

| File | Content |
| --- | --- |
| `session.<uid>.<version>.json` | A version of a session, never changed after it was written |
| `image.<uid>.<sha256>` | An image of a session |
| `deleted.<uid>.<version>` | Marker: this version was deleted. JSON list with the ids of the versions before it |
"""

import hashlib
import json
import logging
import re
from collections import defaultdict
from collections.abc import Collection

from pydantic import TypeAdapter, ValidationError

from jl_teacher.images import ImageData, ImageError, validate_image
from jl_teacher.repository.document_format import (
    MAX_DOCUMENT_BYTES,
    MAX_IMAGE_BYTES,
    DocumentError,
    StoredDocument,
    Version,
    parse_document,
)
from jl_teacher.storage.base import CloudStorage

logger = logging.getLogger(__name__)

NAME = re.compile(r"(session|image|deleted)\.([a-z0-9-]{1,64})\.([0-9a-f]+)(\.json)?")

_HISTORY: TypeAdapter[list[Version]] = TypeAdapter(list[Version])


class Incomplete(Exception):
    """A session has to wait for the next synchronization, because it or its files are changing."""


class SyncFiles:
    """The content of a storage from the time of one listing, updated by the own changes."""

    def __init__(self, storage: CloudStorage):
        self._storage = storage
        self.versions: defaultdict[str, set[str]] = defaultdict(set)  # uid -> ids of the versions
        self.images: defaultdict[str, set[str]] = defaultdict(set)  # uid -> hashes
        self.markers: defaultdict[str, set[str]] = defaultdict(set)  # uid -> deleted versions
        for name in storage.list():
            match = NAME.fullmatch(name)
            if match and name == _name(*match.group(1, 2, 3)) and len(match[3]) == (64 if match[1] == "image" else 32):
                self._group(match[1])[match[2]].add(match[3])

    def _group(self, kind: str) -> defaultdict[str, set[str]]:
        return {"session": self.versions, "image": self.images, "deleted": self.markers}[kind]

    def _write(self, kind: str, uid: str, key: str, data: bytes) -> None:
        self._storage.write(_name(kind, uid, key), data)
        self._group(kind)[uid].add(key)

    def _delete(self, kind: str, uid: str, key: str) -> None:
        self._storage.delete(_name(kind, uid, key))
        self._group(kind)[uid].discard(key)

    def read_version(self, uid: str, version: str) -> StoredDocument | None:
        """Read a version of a session.

        Args:
            uid: The uid of the session.
            version: The id of the version.

        Returns:
            The document, None if the file is missing, too large or not readable.

        Raises:
            NewerFormatError: If this app is too old for it.
            DocumentError: If it is damaged.
        """
        data = self._storage.read(_name("session", uid, version), MAX_DOCUMENT_BYTES)
        document = parse_document(data) if data is not None else None
        if document and document.session.uid != uid:
            raise DocumentError(f"The document {version} belongs to another session than {uid}.")
        return document

    def write_version(self, uid: str, version: str, document: StoredDocument) -> None:
        """Store a version of a session. Its images have to be there already.

        Args:
            uid: The uid of the session.
            version: The id of the version.
            document: The content.
        """
        if version not in self.versions[uid]:
            self._write("session", uid, version, document.to_bytes())

    def delete_version(self, uid: str, version: str) -> None:
        """Delete a version that was replaced or deleted.

        Args:
            uid: The uid of the session.
            version: The id of the version.
        """
        self._delete("session", uid, version)

    def read_image(self, uid: str, sha256: str) -> ImageData | None:
        """Read an image.

        Args:
            uid: The uid of the session.
            sha256: The hash of the image.

        Returns:
            The image, None if it is missing or damaged.
        """
        data = self._storage.read(_name("image", uid, sha256), MAX_IMAGE_BYTES)
        if data is None:
            return None
        try:
            image = validate_image(data, MAX_IMAGE_BYTES)
        except ImageError:
            image = None
        if image is None or hashlib.sha256(data).hexdigest() != sha256:
            logger.warning("The image %s of session %s is damaged", sha256, uid)
            return None
        return image

    def write_image(self, uid: str, sha256: str, data: bytes) -> None:
        """Store an image.

        Args:
            uid: The uid of the session.
            sha256: The hash of the image.
            data: The content.
        """
        self._write("image", uid, sha256, data)

    def mark_deleted(self, uid: str, version: str, history: Collection[str]) -> None:
        """Announce to the other devices that the user deleted this version.

        Args:
            uid: The uid of the session.
            version: The id of the version.
            history: The ids of the earlier versions.
        """
        self._write("deleted", uid, version, json.dumps(sorted(history)).encode())

    def delete_images(self, uid: str) -> None:
        """Delete all images of a session.

        Args:
            uid: The uid of the session.
        """
        for sha256 in sorted(self.images[uid]):
            self._delete("image", uid, sha256)

    def delete_all(self) -> None:
        """Delete all files of the app."""
        for kind in ("session", "image", "deleted"):
            for uid, keys in self._group(kind).items():
                for key in sorted(keys):
                    self._delete(kind, uid, key)

    def deleted_versions(self, uid: str) -> set[str]:
        """All versions that a marker applies to, including the older ones that a device can still have.

        Args:
            uid: The uid of the session.

        Returns:
            The ids of the versions.
        """
        deleted = set(self.markers[uid])
        for version in sorted(self.markers[uid]):
            data = self._storage.read(_name("deleted", uid, version), MAX_DOCUMENT_BYTES)
            try:
                deleted.update(_HISTORY.validate_json(data or b"[]"))
            except ValidationError:
                logger.warning("The marker %s of session %s is damaged", version, uid)
        return deleted


def _name(kind: str, uid: str, key: str) -> str:
    return f"{kind}.{uid}.{key}{'.json' if kind == 'session' else ''}"
