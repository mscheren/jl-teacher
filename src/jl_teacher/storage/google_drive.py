"""Google Drive as a storage. All files are in a visible folder and have a private mark, by which the app finds them.

The scope `drive.file` only shows files that were created with the same OAuth client.
"""

import json
import logging
import secrets
from typing import Any
from urllib.parse import urlsplit

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.storage.base import StorageError
from jl_teacher.storage.connection import DriveConnection
from jl_teacher.storage.drive_api import API_URL, DriveApi
from jl_teacher.storage.http import ATTEMPTS, wait

logger = logging.getLogger(__name__)

FILES_URL = f"{API_URL}/files"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_NAME = "JL Teacher"
FOLDER_TYPE = "application/vnd.google-apps.folder"
FILE_TYPE = "application/octet-stream"
MARK = {"app": "jl-teacher"}
QUERY = "trashed = false and appProperties has { key='app' and value='jl-teacher' }"
FIELDS = "nextPageToken, files(id, name, mimeType, size)"
MULTIPART_LIMIT = 5 * 1024 * 1024
INCOMPLETE = 308
UNEXPECTED = Text("drive.unexpected")


class _File(BaseModel):
    id: str
    name: str = ""
    mimeType: str = ""  # noqa: N815  # pylint: disable=invalid-name  # name in the API
    size: int = 0


class _Page(BaseModel):
    files: list[_File] = []
    nextPageToken: str | None = None  # noqa: N815  # pylint: disable=invalid-name


_Files = dict[str, list[_File]]  # by name


class GoogleDriveStorage:
    """See CloudStorage. Drive allows several files with the same name. Here they have the same content."""

    def __init__(self, connection: DriveConnection, api: DriveApi):
        self._connection = connection
        self._api = api
        self._files: _Files | None = None  # since the last list()
        self._folder: str | None = None

    @property
    def id(self) -> str:
        """The client and the account."""
        return f"google_drive:{self._connection.client_id}:{self._connection.account_id}"

    def check(self) -> None:
        """See CloudStorage. The folder is created with the first file."""
        self.list()

    def list(self) -> set[str]:
        """List the files, see `CloudStorage.list`.

        Returns:
            The names.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        self._files = self._load()
        return set(self._files)

    def _load(self) -> _Files:
        files: _Files = {}
        folder = None
        parameters = {"q": QUERY, "spaces": "drive", "fields": FIELDS, "orderBy": "createdTime", "pageSize": "1000"}
        while True:
            page = self._parse(_Page, self._api.request("GET", FILES_URL, params=parameters))
            for file in page.files:
                if file.mimeType == FOLDER_TYPE:
                    folder = folder or file.id  # the oldest, if several devices created one at the same time
                else:
                    files.setdefault(file.name, []).append(file)
            if not page.nextPageToken:
                break
            parameters["pageToken"] = page.nextPageToken
        self._folder = folder
        return files

    def _known(self) -> _Files:
        if self._files is None:
            self._files = self._load()
        return self._files

    @staticmethod
    def _parse[T: BaseModel](model: type[T], response: httpx2.Response) -> T:
        try:
            return model.model_validate_json(response.content)
        except ValidationError as exc:
            logger.warning("Unexpected answer of Google Drive: %s", exc)
            raise StorageError(UNEXPECTED) from exc

    def read(self, name: str, max_bytes: int) -> bytes | None:
        """Read a file, see `CloudStorage.read`.

        Args:
            name: The name of the file.
            max_bytes: The largest accepted size.

        Returns:
            The content, None if the file is missing or too large.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        for file in self._known().get(name, []):
            if file.size > max_bytes:
                continue
            url = f"{FILES_URL}/{file.id}"
            response = self._api.request("GET", url, expected=(404,), params={"alt": "media"})
            if response.is_success:
                return response.content
        return None

    def write(self, name: str, data: bytes) -> None:
        """Create a file, see `CloudStorage.write`.

        Args:
            name: The name of the file.
            data: The content.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        files = self._known()
        if name in files:
            return
        metadata = {"name": name, "parents": [self._folder_id()], "appProperties": MARK}
        upload = self._upload_small if len(data) <= MULTIPART_LIMIT else self._upload_large
        file = self._parse(_File, upload(metadata, data))
        files[name] = [_File(id=file.id, name=name, size=len(data))]

    def _folder_id(self) -> str:
        if self._folder is None:
            metadata = {"name": FOLDER_NAME, "mimeType": FOLDER_TYPE, "appProperties": MARK}
            self._folder = self._parse(_File, self._api.request("POST", FILES_URL, json=metadata)).id
        return self._folder

    def _upload_small(self, metadata: dict[str, Any], data: bytes) -> httpx2.Response:
        boundary = secrets.token_hex(16)
        head = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(metadata)}\r\n"
            f"--{boundary}\r\nContent-Type: {FILE_TYPE}\r\n\r\n"
        )
        return self._api.request(
            "POST",
            UPLOAD_URL,
            params={"uploadType": "multipart"},
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
            content=head.encode() + data + f"\r\n--{boundary}--\r\n".encode(),
        )

    def _upload_large(self, metadata: dict[str, Any], data: bytes) -> httpx2.Response:
        """Upload in a session that continues after an interruption."""
        start = self._api.request(
            "POST",
            UPLOAD_URL,
            params={"uploadType": "resumable"},
            headers={"X-Upload-Content-Type": FILE_TYPE, "X-Upload-Content-Length": str(len(data))},
            json=metadata,
        )
        url = start.headers.get("Location", "")
        if not url.startswith("https://") or urlsplit(url).netloc != urlsplit(UPLOAD_URL).netloc:
            raise StorageError(UNEXPECTED)
        position = 0
        for attempt in range(ATTEMPTS):
            content_range = f"bytes {position}-{len(data) - 1}/{len(data)}"
            try:
                response = self._api.send("PUT", url, {"Content-Range": content_range}, content=data[position:])
                if response.is_success:
                    return response
                logger.warning("Upload to Google Drive stopped with %d", response.status_code)
            except httpx2.HTTPError as exc:
                logger.warning("Upload to Google Drive interrupted: %s", exc)
            wait(attempt)
            state = self._api.request(
                "PUT", url, expected=(INCOMPLETE,), headers={"Content-Range": f"bytes */{len(data)}"}
            )
            if state.is_success:
                return state
            position = self._received(state)
        raise StorageError(Text("drive.interrupted"))

    @staticmethod
    def _received(response: httpx2.Response) -> int:
        """Number of bytes that Google has. The header has the form `bytes=0-42` and is missing if there are none."""
        last = response.headers.get("Range", "").rpartition("-")[2]
        return int(last) + 1 if last.isdecimal() else 0

    def delete(self, name: str) -> None:
        """Delete a file, see `CloudStorage.delete`.

        Args:
            name: The name of the file.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        for file in self._known().pop(name, []):
            self._api.request("DELETE", f"{FILES_URL}/{file.id}", expected=(404,))
