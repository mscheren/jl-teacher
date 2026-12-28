"""A WebDAV server as a storage, in addition to the common rules in test_storage.py."""

import gzip

import httpx2
import pytest
from pydantic import ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.storage import webdav
from jl_teacher.storage.base import LoginError, StorageError
from jl_teacher.storage.connection import WebDavConnection
from jl_teacher.storage.factory import open_storage
from tests.errors import raises
from tests.fake_webdav import PARENT, PASSWORD, URL, USER


@pytest.fixture
def waits(monkeypatch):
    """The pauses between the attempts, without waiting."""
    pauses = []
    monkeypatch.setattr("jl_teacher.storage.http.time.sleep", pauses.append)
    return pauses


def test_folder_is_created_with_the_first_file(webdav_server, webdav_storage):
    webdav_storage.check()
    assert webdav_server.folders == {PARENT}
    webdav_storage.write("a", b"1")
    assert webdav_storage.list() == {"a"}
    webdav_server.folders.remove(f"{PARENT}JL Teacher/")  # the user deleted it
    webdav_server.files.clear()
    assert webdav_storage.list() == set()
    webdav_storage.write("a", b"1")
    assert webdav_storage.read("a", 10) == b"1"


def test_two_devices_create_the_folder_at_the_same_time(webdav_server, webdav_storage):
    webdav_server.failures.append(409)
    webdav_server.folders.add(f"{PARENT}JL Teacher/")
    webdav_storage.write("a", b"1")
    assert webdav_server.names() == ["a"]


def test_folder_above_is_missing(webdav_server, webdav_storage):
    webdav_server.folders.clear()
    with raises(StorageError, "webdav.no_parent"):
        webdav_storage.write("a", b"1")


def test_folders_are_no_files(webdav_server, webdav_storage):
    webdav_storage.write("a", b"1")
    webdav_server.folders.add(f"{PARENT}JL Teacher/other/")
    assert webdav_storage.list() == {"a"}


@pytest.mark.parametrize(
    "href",
    [
        "/dav/JL%20Teacher/a%20b.json",
        "https://cloud.example.com/dav/JL%20Teacher/a%20b.json",
        "\n  /other/prefix/a%20b.json\n",
        "/dav/x/../../a%20b.json",
    ],
)
def test_names_from_addresses(href):
    content = f'<D:multistatus xmlns:D="DAV:"><D:response><D:href>{href}</D:href></D:response></D:multistatus>'
    assert webdav._names(content.encode()) == {"a b.json"}


BOMB = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>
<d:multistatus xmlns:d="DAV:"><d:response><d:href>&b;</d:href></d:response></d:multistatus>"""
FILE = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/hostname">]>
<d:multistatus xmlns:d="DAV:"><d:response><d:href>&a;</d:href></d:response></d:multistatus>"""


@pytest.mark.parametrize("content", [b"", b"<html>", b"<html></html>", BOMB, FILE, b"\xff\xfe"])
def test_unexpected_listing(webdav_server, webdav_storage, monkeypatch, content):
    monkeypatch.setattr(webdav_server, "_propfind", lambda *_: httpx2.Response(207, content=content))
    with raises(StorageError, "webdav.no_folder"):
        webdav_storage.list()


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (200, "does not belong"),
        (302, "forwards to another address"),
        (403, "does not allow"),
        (405, "does not belong"),
        (418, "error \\(418\\)"),
    ],
)
def test_errors_of_the_server(webdav_server, webdav_storage, status, message):
    webdav_server.failures.append(status)
    with pytest.raises(StorageError, match=message):
        webdav_storage.check()
    assert len(webdav_server.requests) == 1


def test_full_storage(webdav_server, webdav_storage):
    webdav_server.failures.append(507)
    with raises(StorageError, "webdav.full"):
        webdav_storage.write("a", b"1")


def test_wrong_password(webdav_server, webdav_storage):
    webdav_server.password = "changed"  # noqa: S105
    with raises(LoginError, "webdav.wrong_login"):
        webdav_storage.list()


def test_missing_or_unreadable_password(webdav_server):
    connection = WebDavConnection(type="webdav", url=URL, user=USER)
    with pytest.raises(LoginError):
        open_storage(connection, lambda _: None).list()

    def unreadable(_):
        raise StoreError(Text("file.keys_damaged", path="secrets.json"))

    with raises(StorageError, "file.keys_damaged"):
        open_storage(connection, unreadable).list()
    assert webdav_server.requests == []


@pytest.mark.parametrize("failure", [423, 429, 503, httpx2.ReadError("reset")])
def test_temporary_errors_are_repeated(webdav_server, webdav_storage, waits, failure):
    webdav_server.failures.extend([failure] * 3)
    webdav_storage.write("a", b"1")
    assert webdav_server.names() == ["a"]
    assert [int(pause) for pause in waits] == [1, 2, 4]


def test_server_is_not_reachable(webdav_server, webdav_storage, waits):
    webdav_server.failures.append(httpx2.ConnectError("no network"))
    with raises(StorageError, "webdav.not_reachable"):
        webdav_storage.list()
    assert waits == []


def test_compressed_answer_is_limited(webdav_server, webdav_storage, monkeypatch):
    content = gzip.compress(b"0" * 1_000_000)
    answer = httpx2.Response(200, content=content, headers={"Content-Encoding": "gzip"})
    monkeypatch.setattr(webdav_server, "_get", lambda *_: answer)
    assert webdav_storage.read("a", 100_000) is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (" https://dav.example.com/JL Teacher ", "https://dav.example.com/JL%20Teacher/"),
        ("https://dav.example.com/JL%20Teacher//", "https://dav.example.com/JL%20Teacher/"),
        ("https://dav.example.com/日本", "https://dav.example.com/%E6%97%A5%E6%9C%AC/"),
        ("http://192.168.1.5:8080/dav", "http://192.168.1.5:8080/dav/"),
    ],
)
def test_address(url, expected):
    assert WebDavConnection(type="webdav", url=url, user="a").url == expected


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://dav.example.com/x", "password is not encrypted"),
        ("https://user:secret@dav.example.com/x", "without a user name"),
        ("https://dav.example.com/x?a=1", "without a user name"),
        ("ftp://dav.example.com", "starts with https"),
        ("", "starts with https"),
    ],
)
def test_invalid_address(url, message):
    with pytest.raises(ValidationError, match=message):
        WebDavConnection(type="webdav", url=url, user="a")


def test_password_is_not_in_the_log(webdav_server, webdav_storage, caplog):
    caplog.set_level("DEBUG")
    webdav_storage.write("a", b"1")
    webdav_server.failures.append(403)
    with pytest.raises(StorageError):
        webdav_storage.list()
    assert PASSWORD not in caplog.text
