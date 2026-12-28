"""A folder on a WebDAV server as a storage, for example of Nextcloud.

The answers of the server are untrusted: their size is limited, and the XML parser does not expand entities.
"""

import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, unquote, urlsplit
from xml.etree.ElementTree import Element, ParseError  # nosec B405  # only types, see fromstring

import httpx2
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.storage.base import LoginError, StorageError
from jl_teacher.storage.connection import WebDavConnection
from jl_teacher.storage.http import send_repeatedly
from jl_teacher.urls import host

logger = logging.getLogger(__name__)

MAX_LISTING_BYTES = 50 * 1024 * 1024
MAX_ANSWER_BYTES = 1024 * 1024  # other answers, which are not used
PROPERTIES = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/></d:prop></d:propfind>'
NOT_REACHABLE = Text("webdav.not_reachable")
WRONG_LOGIN = Text("webdav.wrong_login")
NO_FOLDER = Text("webdav.no_folder")
MESSAGES = {
    403: Text("webdav.forbidden"),
    405: NO_FOLDER,
    409: Text("webdav.no_parent"),
    413: Text("webdav.too_large"),
    501: NO_FOLDER,
    507: Text("webdav.full"),
}


def password_name(connection: WebDavConnection) -> str:
    """Name of the password in the secret store. It contains the host, so it is never sent to another server.

    Args:
        connection: The server and the folder.

    Returns:
        The name for the secret store.
    """
    return f"webdav_password@{host(connection.url)}"


def _is_temporary(response: httpx2.Response) -> bool:
    return response.status_code in (423, 429, 500, 502, 503, 504)


def _names(content: bytes) -> set[str]:
    """The names of the files in the answer to PROPFIND.

    Raises:
        StorageError: If the answer is not valid.
    """
    try:
        root: Element = fromstring(content)
    except (ParseError, DefusedXmlException, ValueError) as exc:
        logger.warning("Unexpected answer of the WebDAV server: %s", exc)
        raise StorageError(NO_FOLDER) from exc
    if root.tag != "{DAV:}multistatus":
        raise StorageError(NO_FOLDER)
    names = set()
    for item in root.iterfind("{DAV:}response"):
        if item.find(".//{DAV:}collection") is None:
            path = urlsplit(item.findtext("{DAV:}href", "").strip()).path
            names.add(unquote(path).rpartition("/")[2])
    return names - {""}


class WebDavStorage:
    """See CloudStorage. The folder is created if it is missing, but not the one above it."""

    def __init__(self, connection: WebDavConnection, client: httpx2.Client, get_secret: Callable[[str], str | None]):
        self._connection = connection
        self._client = client
        self._get_secret = get_secret

    @property
    def id(self) -> str:
        """The folder and the user."""
        return f"webdav:{self._connection.user}@{self._connection.url}"

    def _password(self) -> str:
        try:
            password = self._get_secret(password_name(self._connection))
        except StoreError as exc:
            raise StorageError(exc.text) from exc
        if not password:
            raise LoginError(WRONG_LOGIN)
        return password

    def _request(
        self,
        method: str,
        name: str = "",
        expected: tuple[int, ...] = (),
        max_bytes: int = MAX_ANSWER_BYTES,
        **values: Any,
    ) -> httpx2.Response:
        """Send a request for a file, by default for the folder.

        Args:
            method: HTTP or WebDAV method.
            name: Name of the file.
            expected: Status codes that are no errors, in addition to the successful ones.
            max_bytes: The answer has no content if it is larger. Its status is then 413.
            values: Other parameters of `httpx2.Client.stream`.

        Raises:
            LoginError: If the server rejects the login.
            StorageError: If the request fails.
        """
        url = f"{self._connection.url}{quote(name)}"
        auth = httpx2.BasicAuth(self._connection.user, self._password())

        def _send() -> httpx2.Response:
            with self._client.stream(method, url, auth=auth, **values) as response:
                data = bytearray()
                for part in response.iter_bytes():
                    data += part
                    if len(data) > max_bytes:
                        return httpx2.Response(413)
            return httpx2.Response(response.status_code, content=bytes(data))

        response = send_repeatedly(_send, _is_temporary, NOT_REACHABLE)
        status = response.status_code
        if response.is_success or status in expected:
            return response
        logger.warning("The WebDAV server answered %s with %d", method, status)
        if status == 401:
            raise LoginError(WRONG_LOGIN)
        if response.is_redirect:
            raise StorageError(Text("webdav.redirect"))
        raise StorageError(MESSAGES.get(status, Text("webdav.error", status=status)))

    def check(self) -> None:
        """See CloudStorage."""
        self.list()

    def list(self) -> set[str]:
        """List the files, see `CloudStorage.list`. A missing folder is empty, `write` creates it.

        Returns:
            The names.

        Raises:
            LoginError: If the server rejects the login.
            StorageError: If the request fails or the address is not a folder.
        """
        headers = {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"}
        response = self._request("PROPFIND", "", (404, 413), MAX_LISTING_BYTES, headers=headers, content=PROPERTIES)
        if response.status_code == 404:
            return set()
        if response.status_code != 207:
            raise StorageError(NO_FOLDER)
        return _names(response.content)

    def read(self, name: str, max_bytes: int) -> bytes | None:
        """Read a file, see `CloudStorage.read`.

        Args:
            name: The name of the file.
            max_bytes: The largest accepted size.

        Returns:
            The content, None if the file is missing or too large.

        Raises:
            LoginError: If the server rejects the login.
            StorageError: If the request fails.
        """
        response = self._request("GET", name, (404, 413), max_bytes)
        return response.content if response.is_success else None

    def write(self, name: str, data: bytes) -> None:
        """Create a file, see `CloudStorage.write`.

        Args:
            name: The name of the file.
            data: The content.

        Raises:
            LoginError: If the server rejects the login.
            StorageError: If the request fails.
        """
        headers = {"Content-Type": "application/octet-stream"}
        response = self._request("PUT", name, (404, 409), headers=headers, content=data)
        if not response.is_success:
            self._request("MKCOL", "", (405,))  # 405: another device created it
            self._request("PUT", name, headers=headers, content=data)

    def delete(self, name: str) -> None:
        """Delete a file, see `CloudStorage.delete`.

        Args:
            name: The name of the file.

        Raises:
            LoginError: If the server rejects the login.
            StorageError: If the request fails.
        """
        self._request("DELETE", name, (404,))
