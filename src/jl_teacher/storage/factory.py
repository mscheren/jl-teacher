"""Creates the storage for a connection."""

from pathlib import Path

from jl_teacher.storage.base import CloudStorage
from jl_teacher.storage.connection import Connection
from jl_teacher.storage.folder import FolderStorage


def open_storage(connection: Connection) -> CloudStorage:
    """The storage of a connection. Nothing is transferred yet."""
    return FolderStorage(Path(connection.path).expanduser())
