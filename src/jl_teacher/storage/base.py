"""What the synchronization needs from a storage."""

from typing import Protocol

from jl_teacher.catalogue import UserError


class StorageError(UserError):
    """The storage cannot be used at the moment."""


class LoginError(StorageError):
    """The user has to connect the storage again."""


class CloudStorage(Protocol):
    """A flat folder of files. All methods except `id` raise a StorageError if the storage cannot be reached."""

    @property
    def id(self) -> str:
        """Identifies the account and the folder."""

    def check(self) -> None:
        """Test whether the storage can be used, and prepare it for the first use."""

    def list(self) -> set[str]:
        """The names of all files."""

    def read(self, name: str, max_bytes: int) -> bytes | None:
        """Read a file.

        Args:
            name: The name of the file.
            max_bytes: The largest accepted size.

        Returns:
            The content, None if the file is missing, too large or cannot be read.
        """

    def write(self, name: str, data: bytes) -> None:
        """Create a file as a whole. An existing file with this name has the same content and may be kept.

        Args:
            name: The name of the file.
            data: The content.
        """

    def delete(self, name: str) -> None:
        """Delete a file. A missing one is no error.

        Args:
            name: The name of the file.
        """
