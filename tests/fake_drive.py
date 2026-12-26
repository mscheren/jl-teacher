"""Simulated Google login and Google Drive with the behaviour that the documentation describes."""

import base64
import hashlib
import json
import re
from collections import deque
from itertools import count
from urllib.parse import parse_qs, urlsplit

import httpx2

from jl_teacher.storage.google_drive import FOLDER_TYPE

CLIENT_ID = "1234-test.apps.googleusercontent.com"
CLIENT_SECRET = "client-secret"  # noqa: S105
EMAIL = "learner@example.com"
SCOPE = "https://www.googleapis.com/auth/drive.file"
API = "https://www.googleapis.com"


def _error(status, reason=""):
    return httpx2.Response(status, json={"error": {"code": status, "errors": [{"reason": reason}]}})


class FakeDrive:
    """One account. `failures` contains answers (status, reason) or exceptions for the next requests to the API."""

    page_size = 2

    def __init__(self):
        self.account = "account-1"
        self.scope = SCOPE
        self.files = {}  # id -> metadata and data
        self.requests = []
        self.failures = deque()
        self.access_tokens = set()
        self.refresh_tokens = set()
        self.challenges = {}  # code -> PKCE challenge and redirect address
        self.uploads = {}  # id of the session -> metadata, size and received data
        self.interrupt_after = deque()  # bytes that a large upload receives before the connection breaks
        self._ids = count(1)

    def client(self):
        """Replaces `http_client`."""
        return httpx2.Client(transport=httpx2.MockTransport(self.handle))

    def new_id(self, kind):
        return f"{kind}-{next(self._ids)}"

    def agree(self, url):
        """The user agrees on the page of Google. Returns the address with the answer."""
        query = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        assert (query["response_type"], query["access_type"], query["scope"]) == ("code", "offline", SCOPE)
        assert (query["client_id"], query["code_challenge_method"]) == (CLIENT_ID, "S256")
        code = self.new_id("code")
        self.challenges[code] = query["code_challenge"], query["redirect_uri"]
        return f"{query['redirect_uri']}?state={query['state']}&code={code}&scope={SCOPE}"

    def revoke(self):
        """The user removes the access in the Google account."""
        self.access_tokens.clear()
        self.refresh_tokens.clear()

    def names(self):
        """The names of all files except the folder."""
        return sorted(file["name"] for file in self.files.values() if file["mimeType"] != FOLDER_TYPE)

    def folders(self):
        return [file for file in self.files.values() if file["mimeType"] == FOLDER_TYPE]

    def handle(self, request):
        url = str(request.url).split("?", maxsplit=1)[0]
        self.requests.append(f"{request.method} {url}")
        if url == "https://oauth2.googleapis.com/token":
            return self._token({key: value[0] for key, value in parse_qs(request.content.decode()).items()})
        if request.headers["Authorization"].removeprefix("Bearer ") not in self.access_tokens:
            return _error(401, "authError")
        if self.failures:
            failure = self.failures.popleft()
            if isinstance(failure, Exception):
                raise failure
            return _error(*failure)
        path = url.removeprefix(API)
        if path == "/drive/v3/about":
            return httpx2.Response(200, json={"user": {"permissionId": self.account, "emailAddress": EMAIL}})
        if path == "/upload/drive/v3/files":
            return self._upload(request)
        assert path.startswith("/drive/v3/files")
        file_id = path.removeprefix("/drive/v3/files").strip("/")
        return self._file(request, file_id) if file_id else self._files(request)

    def _token(self, values):
        if (values["client_id"], values["client_secret"]) != (CLIENT_ID, CLIENT_SECRET):
            return httpx2.Response(401, json={"error": "invalid_client"})
        answer = {"access_token": self.new_id("access"), "expires_in": 3600, "scope": self.scope}
        if values["grant_type"] == "authorization_code":
            challenge, redirect_uri = self.challenges.pop(values["code"], (None, None))
            digest = base64.urlsafe_b64encode(hashlib.sha256(values["code_verifier"].encode()).digest())
            if challenge != digest.decode().rstrip("=") or redirect_uri != values["redirect_uri"]:
                return httpx2.Response(400, json={"error": "invalid_grant"})
            answer["refresh_token"] = self.new_id("refresh")
            self.refresh_tokens.add(answer["refresh_token"])
        elif values["refresh_token"] not in self.refresh_tokens:
            return httpx2.Response(400, json={"error": "invalid_grant"})
        self.access_tokens.add(answer["access_token"])
        return httpx2.Response(200, json=answer)

    def _create(self, metadata, data=b""):
        file_id = self.new_id("file")
        for parent in metadata.get("parents", []):
            if parent not in self.files:
                return _error(404, "notFound")
        self.files[file_id] = {"mimeType": "application/octet-stream", **metadata, "data": data, "trashed": False}
        return httpx2.Response(200, json={"id": file_id, "name": metadata["name"]})

    def _is_trashed(self, file):
        return file["trashed"] or any(self.files[parent]["trashed"] for parent in file.get("parents", []))

    def _files(self, request):
        if request.method == "POST":
            return self._create(json.loads(request.content))
        values = request.url.params
        assert values["q"] == "trashed = false and appProperties has { key='app' and value='jl-teacher' }"
        assert (values["orderBy"], values["spaces"]) == ("createdTime", "drive")
        found = [
            {"id": key, "name": file["name"], "mimeType": file["mimeType"], "size": str(len(file["data"]))}
            for key, file in self.files.items()
            if file.get("appProperties") == {"app": "jl-teacher"} and not self._is_trashed(file)
        ]
        for file in found:
            if file["mimeType"] == FOLDER_TYPE:
                del file["size"]
        start = int(values.get("pageToken", 0))
        end = start + self.page_size
        more = {"nextPageToken": str(end)} if end < len(found) else {}
        return httpx2.Response(200, json={**more, "files": found[start:end]})

    def _file(self, request, file_id):
        if file_id not in self.files:
            return _error(404, "notFound")
        if request.method == "DELETE":
            del self.files[file_id]
            return httpx2.Response(204)
        assert request.url.params["alt"] == "media"
        return httpx2.Response(200, content=self.files[file_id]["data"])

    def _upload(self, request):
        session = request.url.params.get("upload_id")
        if session:
            return self._continue(request, session)
        if request.url.params["uploadType"] == "resumable":
            session = self.new_id("session")
            size = int(request.headers["X-Upload-Content-Length"])
            self.uploads[session] = json.loads(request.content), size, b""
            location = f"{API}/upload/drive/v3/files?uploadType=resumable&upload_id={session}"
            return httpx2.Response(200, headers={"Location": location})
        assert len(request.content) <= 5 * 1024 * 1024 + 2000
        boundary = re.fullmatch(r"multipart/related; boundary=(\w+)", request.headers["Content-Type"])[1].encode()
        start, first, second, end = request.content.split(b"--" + boundary)
        assert (start, end) == (b"", b"--\r\n")
        metadata, data = (part.split(b"\r\n\r\n", 1)[1][:-2] for part in (first, second))
        return self._create(json.loads(metadata), data)

    def _continue(self, request, session):
        metadata, size, received = self.uploads[session]
        start, total = re.fullmatch(r"bytes (\*|\d+)(?:-\d+)?/(\d+)", request.headers["Content-Range"]).groups()
        assert int(total) == size
        if start != "*":
            assert int(start) == len(received)
            data = request.content
            if self.interrupt_after:
                data = data[: self.interrupt_after.popleft()]
            received += data
            self.uploads[session] = metadata, size, received
            if len(received) < size:
                raise httpx2.ReadError("Connection reset")
        if len(received) == size:
            return self._create(metadata, received)
        headers = {"Range": f"bytes=0-{len(received) - 1}"} if received else {}
        return httpx2.Response(308, headers=headers)
