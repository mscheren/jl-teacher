"""Private files next to the database, for example the settings from the UI."""

import os
import tempfile
from pathlib import Path

from jl_teacher.catalogue import Text, UserError


class StoreError(UserError):
    """A stored file cannot be read or written. The text contains no stored values."""


def read_private(path: Path) -> bytes | None:
    """Read a file.

    Args:
        path: The file.

    Returns:
        The content, None if the file does not exist.

    Raises:
        StoreError: If the file cannot be read.
    """
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StoreError(Text("file.not_read", path=path, reason=exc.strerror)) from exc


def set_aside(path: Path) -> None:
    """Rename the file to `<name>.bak`, replacing an older copy.

    Args:
        path: The file.

    Raises:
        StoreError: If the file cannot be renamed.
    """
    try:
        path.replace(path.with_name(f"{path.name}.bak"))
    except OSError as exc:
        raise StoreError(Text("file.not_renamed", path=path, reason=exc.strerror)) from exc


def write_private(path: Path, content: bytes) -> None:
    """Replace the file as a whole, so an interrupted write leaves the old one.

    Only the owner can read the file. On Windows the permissions of the folder apply.

    Args:
        path: The file. Missing folders are created.
        content: The new content.

    Raises:
        StoreError: If the file cannot be written.
    """
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # mkstemp creates the file with mode 0600
        descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    except OSError as exc:
        if temporary:
            temporary.unlink(missing_ok=True)
        raise StoreError(Text("file.not_written", path=path, reason=exc.strerror)) from exc
