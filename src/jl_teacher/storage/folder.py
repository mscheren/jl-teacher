"""A folder of the computer as a storage, for example inside the folder of a sync program."""

import logging
import os
import tempfile
from pathlib import Path

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError, write_private
from jl_teacher.storage.base import StorageError

logger = logging.getLogger(__name__)


class FolderStorage:
    """See CloudStorage."""

    def __init__(self, path: Path):
        self._path = path

    @property
    def id(self) -> str:
        """The path."""
        return f"folder:{self._path}"

    def check(self) -> None:
        """Try to write in the folder.

        Raises:
            StorageError: If this is not possible.
        """
        if not self._path.is_absolute():
            raise StorageError(Text("folder.not_absolute"))
        self._path_of_folder()
        try:
            with tempfile.TemporaryFile(dir=self._path):
                pass
        except OSError as exc:
            raise StorageError(Text("folder.not_writable", reason=exc.strerror)) from exc

    def _path_of_folder(self) -> Path:
        """The folder. It is not created, because a missing one can be on a drive that is not connected."""
        if not self._path.is_dir():
            raise StorageError(Text("folder.missing", path=self._path))
        return self._path

    def list(self) -> set[str]:
        """List the files, see `CloudStorage.list`.

        Returns:
            The names.

        Raises:
            StorageError: If the folder cannot be read.
        """
        try:
            return {entry.name for entry in os.scandir(self._path_of_folder())}
        except OSError as exc:
            raise StorageError(Text("folder.not_readable", path=self._path, reason=exc.strerror)) from exc

    def read(self, name: str, max_bytes: int) -> bytes | None:
        """Read a file, see `CloudStorage.read`.

        Args:
            name: The name of the file.
            max_bytes: The largest accepted size.

        Returns:
            The content, None if the file is missing, too large or cannot be read.

        Raises:
            StorageError: If the folder is missing.
        """
        try:
            with (self._path_of_folder() / name).open("rb") as file:
                data = file.read(max_bytes + 1)
        except OSError as exc:
            logger.warning("The file %s cannot be read: %s", name, exc.strerror)
            return None
        return data if len(data) <= max_bytes else None

    def write(self, name: str, data: bytes) -> None:
        """Create a file, see `CloudStorage.write`.

        It gets its name at the end, so that no sync program uploads half of it.

        Args:
            name: The name of the file.
            data: The content.

        Raises:
            StorageError: If the file cannot be written.
        """
        try:
            write_private(self._path_of_folder() / name, data)
        except StoreError as exc:
            raise StorageError(exc.text) from exc

    def delete(self, name: str) -> None:
        """Delete a file, see `CloudStorage.delete`.

        Args:
            name: The name of the file.

        Raises:
            StorageError: If the file cannot be deleted.
        """
        try:
            (self._path_of_folder() / name).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(Text("folder.not_deleted", name=name, path=self._path, reason=exc.strerror)) from exc
