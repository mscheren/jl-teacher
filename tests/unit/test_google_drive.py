"""Google Drive as a storage, in addition to the common rules in test_storage.py."""

import httpx2
import pytest

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.storage import http
from jl_teacher.storage.base import LoginError, StorageError
from jl_teacher.storage.oauth import refresh_token_name
from tests.errors import raises
from tests.fake_drive import CLIENT_ID


@pytest.fixture
def waits(monkeypatch):
    """The pauses between the attempts, without waiting."""
    pauses = []
    monkeypatch.setattr("jl_teacher.storage.http.time.sleep", pauses.append)
    return pauses


def test_all_pages_are_read(drive, drive_storage):
    names = {f"image.x.{number}" for number in range(7)}
    for name in names:
        drive_storage.write(name, b"x")
    drive.requests.clear()
    assert drive_storage.list() == names
    assert len(drive.requests) == 4


def test_files_are_in_a_visible_folder(drive, drive_storage, open_drive):
    drive_storage.check()
    assert drive.files == {}
    drive_storage.write("a", b"1")
    open_drive().write("b", b"2")
    [folder] = drive.folders()
    assert folder["name"] == "JL Teacher"
    assert len({tuple(file["parents"]) for file in drive.files.values() if file is not folder}) == 1


def test_two_devices_create_the_folder_at_the_same_time(drive, open_drive):
    first, second = open_drive(), open_drive()
    first.list()
    second.list()
    first.write("a", b"1")
    second.write("b", b"2")
    assert len(drive.folders()) == 2
    third = open_drive()
    assert third.list() == {"a", "b"}
    third.write("c", b"3")
    parents = {file["name"]: file.get("parents") for file in drive.files.values()}
    assert parents["c"] == parents["a"] != parents["b"]


def test_folder_in_the_trash_counts_as_missing(drive, drive_storage):
    drive_storage.write("a", b"1")
    drive.folders()[0]["trashed"] = True
    assert drive_storage.list() == set()
    drive_storage.write("a", b"1")
    assert drive_storage.list() == {"a"}
    assert len(drive.folders()) == 2


def test_duplicates_are_one_file(drive, open_drive):
    first, second = open_drive(), open_drive()
    second.list()
    first.write("a", b"1")
    second.write("a", b"1")
    assert drive.names() == ["a", "a"]
    assert first.list() == {"a"}
    del drive.files[next(key for key, file in drive.files.items() if file["name"] == "a")]
    assert first.read("a", 10) == b"1"  # one of them was deleted in the meantime
    second.list()
    second.delete("a")
    assert drive.names() == []


def test_deleted_by_another_device(drive, drive_storage, open_drive):
    drive_storage.write("a", b"1")
    open_drive().delete("a")
    assert drive_storage.read("a", 10) is None
    drive_storage.delete("a")


def test_access_token_is_renewed(drive, drive_storage):
    drive_storage.list()
    drive_storage.list()
    assert sum("oauth2" in request for request in drive.requests) == 1
    drive.access_tokens.clear()
    drive_storage.list()
    assert sum("oauth2" in request for request in drive.requests) == 2


def test_expired_access_token_is_not_used(drive, drive_storage, monkeypatch):
    drive_storage.list()
    monkeypatch.setattr("jl_teacher.storage.oauth.EXPIRY_MARGIN", 3601)
    drive.access_tokens.clear()
    drive_storage.list()
    drive.requests.clear()
    drive_storage.list()
    assert "oauth2" in drive.requests[0]


def test_revoked_login(drive, drive_storage):
    drive_storage.list()
    drive.revoke()
    with raises(LoginError, "drive.login_expired"):
        drive_storage.list()


def test_login_that_is_always_rejected(drive, drive_storage, monkeypatch):
    monkeypatch.setattr(drive, "access_tokens", frozenset())
    monkeypatch.setattr(drive, "_token", lambda _: httpx2.Response(200, json={"access_token": "x", "expires_in": 9}))
    with pytest.raises(LoginError):
        drive_storage.list()


def test_missing_or_unreadable_secrets(open_drive, drive_secrets):
    del drive_secrets[refresh_token_name(CLIENT_ID)]
    with pytest.raises(LoginError):
        open_drive().list()

    def unreadable(_):
        raise StoreError(Text("file.keys_damaged", path="secrets.json"))

    with raises(StorageError, "file.keys_damaged"):
        open_drive(unreadable).list()


def test_changed_client_secret(drive_storage, drive_secrets):
    for name in drive_secrets:
        drive_secrets[name] = "x"
    with raises(LoginError, "drive.client_rejected"):
        drive_storage.list()


@pytest.mark.parametrize(
    "failure", [(429, "rateLimitExceeded"), (403, "userRateLimitExceeded"), (503, ""), httpx2.ReadError("reset")]
)
def test_temporary_errors_are_repeated(drive, drive_storage, waits, failure):
    drive.failures.extend([failure] * 3)
    assert drive_storage.list() == set()
    assert [int(pause) for pause in waits] == [1, 2, 4]


def test_repetition_ends(drive, drive_storage, waits):
    drive.failures.extend([(500, "")] * 20)
    with raises(StorageError, "drive.error", status=500):
        drive_storage.list()
    assert len(waits) == 4


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ((403, "accessNotConfigured"), "not activated"),
        ((403, "storageQuotaExceeded"), "full"),
        ((403, "insufficientPermissions"), "sign in again"),
        ((400, "badRequest"), "error \\(400\\)"),
        (httpx2.ConnectError("no network"), "not reachable"),
    ],
)
def test_other_errors_are_reported_at_once(drive, drive_storage, waits, failure, message):
    drive.failures.append(failure)
    with pytest.raises(StorageError, match=message):
        drive_storage.list()
    assert waits == []


@pytest.mark.parametrize("content", [b"<html>", b"[]"])
def test_unexpected_answer(drive, drive_storage, monkeypatch, content):
    monkeypatch.setattr(drive, "_files", lambda _: httpx2.Response(200, content=content))
    with raises(StorageError, "drive.unexpected"):
        drive_storage.list()


LARGE = bytes(range(256)) * 4 * 1024 * 6  # 6 MB


@pytest.mark.parametrize("interruptions", [[], [0], [1_000_000], [262_144, 0, 3_000_000]])
def test_large_upload_continues(drive, drive_storage, waits, interruptions):
    drive.interrupt_after.extend(interruptions)
    drive_storage.write("large", LARGE)
    assert drive_storage.read("large", len(LARGE)) == LARGE
    assert drive.names() == ["large"]
    assert len(waits) == len(interruptions)


def test_large_upload_that_never_ends(drive, drive_storage, waits):
    drive.interrupt_after.extend([1] * 20)
    with raises(StorageError, "drive.interrupted"):
        drive_storage.write("large", LARGE)
    assert drive.names() == []
    assert waits


def test_login_is_not_sent_to_another_server(drive, drive_storage, monkeypatch):
    answer = httpx2.Response(200, headers={"Location": "https://example.com/upload"})
    drive_storage.write("a", b"1")
    monkeypatch.setattr(drive, "_upload", lambda _: answer)
    with raises(StorageError, "drive.unexpected"):
        drive_storage.write("large", LARGE)
    assert not any("example.com" in request for request in drive.requests)


def test_secrets_are_not_in_the_log(drive, drive_storage, drive_secrets, caplog):
    caplog.set_level("DEBUG")
    drive_storage.write("a", b"1")
    drive.revoke()
    with pytest.raises(LoginError):
        drive_storage.list()
    assert not any(value in caplog.text for value in [*drive_secrets.values(), "access-"])


def _unreachable(_):
    raise httpx2.ConnectError("no network")


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (_unreachable, "not reachable"),
        (lambda _: httpx2.Response(200, content=b"<html>"), "unexpected answer"),
        (lambda _: httpx2.Response(503, json={"error": "backend_error"}), "error \\(503\\)"),
    ],
)
def test_token_endpoint_fails(drive, drive_storage, monkeypatch, answer, message):
    monkeypatch.setattr(drive, "_token", answer)
    with pytest.raises(StorageError, match=message) as error:
        drive_storage.list()
    assert not isinstance(error.value, LoginError)


def test_client_does_not_follow_redirects():
    with http.http_client() as client:
        assert not client.follow_redirects
