"""Creates the storage for a connection."""

from collections.abc import Callable
from pathlib import Path

from jl_teacher.storage import http
from jl_teacher.storage.base import CloudStorage
from jl_teacher.storage.connection import Connection, FolderConnection, WebDavConnection
from jl_teacher.storage.drive_api import DriveApi
from jl_teacher.storage.folder import FolderStorage
from jl_teacher.storage.google_drive import GoogleDriveStorage
from jl_teacher.storage.oauth import AccessTokens, client_secret_name, refresh_token_name
from jl_teacher.storage.webdav import WebDavStorage, password_name


def open_storage(connection: Connection, get_secret: Callable[[str], str | None]) -> CloudStorage:
    """The storage of a connection. Nothing is transferred yet.

    Args:
        connection: From the settings or the UI.
        get_secret: Returns a secret by its name, see `secret_names`. Called when the storage needs it.

    Returns:
        The storage.
    """
    if isinstance(connection, FolderConnection):
        return FolderStorage(Path(connection.path).expanduser())
    client = http.http_client()
    if isinstance(connection, WebDavConnection):
        return WebDavStorage(connection, client, get_secret)
    return GoogleDriveStorage(connection, DriveApi(client, AccessTokens(client, connection.client_id, get_secret)))


def secret_names(connection: Connection | None) -> set[str]:
    """The secrets that belong to a connection.

    Args:
        connection: From the settings or the UI, None if there is none.

    Returns:
        The names in the secret store.
    """
    if connection is None or isinstance(connection, FolderConnection):
        return set()
    if isinstance(connection, WebDavConnection):
        return {password_name(connection)}
    return {client_secret_name(connection.client_id), refresh_token_name(connection.client_id)}
