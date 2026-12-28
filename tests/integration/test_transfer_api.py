"""Export and import of the sessions through the API."""

import re
import tempfile

import pytest

from jl_teacher.repository.transfer import NOT_AN_EXPORT
from jl_teacher.web import transfer


@pytest.fixture(autouse=True)
def temporary_files(tmp_path, monkeypatch):
    """The folder for temporary files, which has to be empty after every test."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    yield folder
    assert list(folder.iterdir()) == []


def test_export_and_import(client):
    session = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]
    response = client.get("/api/export")
    assert response.status_code == 200
    assert re.search(r"attachment; filename=jl-teacher-\d{4}-\d\d-\d\d\.db", response.headers["Content-Disposition"])
    assert response.headers["Cache-Control"] == "no-store"
    file = response.data
    response.close()
    assert client.post("/api/import", data=file).get_json() == {"added": 0, "skipped": 1}
    client.delete(f"/api/sessions/{session['id']}")
    assert client.post("/api/import", data=file).get_json() == {"added": 1, "skipped": 0}
    (imported,) = client.get("/api/sessions?kind=kanji").get_json()["sessions"]
    assert imported == {**session, "id": session["id"] + 1}


@pytest.mark.parametrize("data", [b"", b"no database"])
def test_invalid_file(client, data):
    response = client.post("/api/import", data=data)
    assert (response.status_code, response.get_json()) == (400, {"error": str(NOT_AN_EXPORT)})


def test_import_has_its_own_size_limit(app, client, monkeypatch):
    app.config["MAX_CONTENT_LENGTH"] = 5
    assert client.post("/api/import", data=b"0123456789").status_code == 400  # read, but not a database
    monkeypatch.setattr(transfer, "MAX_IMPORT_BYTES", 5)
    assert client.post("/api/import", data=b"0123456789").status_code == 413


def test_failed_export_leaves_no_files(client, monkeypatch):
    def broken(_db_path, target):
        target.write_bytes(b"part")
        raise OSError("disk full")

    monkeypatch.setattr(transfer, "export_sessions", broken)
    assert client.get("/api/export").status_code == 500
