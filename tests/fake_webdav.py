"""Simulated WebDAV server whose answers look like the ones of Nextcloud."""

import base64
from collections import deque
from urllib.parse import quote, unquote

import httpx2

USER = "learner"
PASSWORD = "app password"  # noqa: S105
PARENT = "/remote.php/dav/files/learner/"
URL = f"https://cloud.example.com{PARENT}JL%20Teacher/"

ENTRY = """<d:response><d:href>{href}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype></d:prop>
<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"""
ANSWER = """<?xml version="1.0"?>
<d:multistatus xmlns:d="DAV:" xmlns:s="http://sabredav.org/ns" xmlns:oc="http://owncloud.org/ns">{}</d:multistatus>"""


class FakeWebDav:
    """One user. `failures` contains status codes or exceptions for the next requests."""

    def __init__(self):
        self.password = PASSWORD
        self.folders = {PARENT}
        self.files = {}  # path -> content
        self.requests = []
        self.failures = deque()

    def client(self):
        """Replaces `http_client`."""
        return httpx2.Client(transport=httpx2.MockTransport(self.handle))

    def names(self):
        return sorted(path.rpartition("/")[2] for path in self.files)

    def handle(self, request):
        path = unquote(request.url.raw_path.decode())
        self.requests.append(f"{request.method} {path}")
        assert request.url.host == "cloud.example.com"
        if self.failures:
            failure = self.failures.popleft()
            if isinstance(failure, Exception):
                raise failure
            return httpx2.Response(failure)
        login = base64.b64encode(f"{USER}:{self.password}".encode()).decode()
        if request.headers.get("Authorization") != f"Basic {login}":
            return httpx2.Response(401, headers={"WWW-Authenticate": "Basic"})
        return getattr(self, f"_{request.method.lower()}")(request, path)

    def _propfind(self, request, path):
        assert request.headers["Depth"] == "1"
        if path not in self.folders:
            return httpx2.Response(404)
        entries = [ENTRY.format(href=quote(path), kind="<d:collection/>")]
        for name in [*self.files, *self.folders]:
            if name != path and name.startswith(path) and "/" not in name[len(path) :].rstrip("/"):
                entries.append(ENTRY.format(href=quote(name), kind="<d:collection/>" if name[-1] == "/" else ""))
        return httpx2.Response(207, text=ANSWER.format("".join(entries)))

    def _mkcol(self, _request, path):
        if path in self.folders:
            return httpx2.Response(405)
        if path.rstrip("/").rpartition("/")[0] + "/" not in self.folders:
            return httpx2.Response(409)
        self.folders.add(path)
        return httpx2.Response(201)

    def _put(self, request, path):
        if path.rpartition("/")[0] + "/" not in self.folders:
            return httpx2.Response(409)
        is_new = path not in self.files
        self.files[path] = request.content
        return httpx2.Response(201 if is_new else 204)

    def _get(self, _request, path):
        return httpx2.Response(200, content=self.files[path]) if path in self.files else httpx2.Response(404)

    def _delete(self, _request, path):
        return httpx2.Response(204 if self.files.pop(path, None) is not None else 404)
