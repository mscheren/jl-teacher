"""Impressions API: add, list, change and practise again."""

import io
from contextlib import closing

import pytest

from jl_teacher.db import connect, transaction
from jl_teacher.llm.schemas.impression import PhotoReading
from jl_teacher.repository.sessions import FUNCTIONS
from jl_teacher.services.impressions import MAX_TEXT_LENGTH
from jl_teacher.services.photo_reading import UNUSABLE
from jl_teacher.web import impressions as api
from tests.fakes import PNG, photo_reading


def _add(client, **fields):
    return client.post("/api/impressions", data=fields, content_type="multipart/form-data")


def _photo(client, data=PNG, **fields):
    return _add(client, image=(io.BytesIO(data), "photo.png"), **fields)


def _all(client):
    return client.get("/api/impressions").get_json()["impressions"]


def test_text(client, llm):
    response = _add(client, text=" お先に失礼します。\r\n", note="colleague")
    assert response.status_code == 201
    data = response.get_json()
    assert data["session"]["name"] == "お先に失礼します。"
    assert data["impression"] == {
        "source": "text",
        "text": "お先に失礼します。",
        "note": "colleague",
        "revision": 1,
    }
    assert data["render"] is None
    assert _all(client) == [data]
    assert llm.calls == []


def test_spoken_text(client):
    assert _add(client, text="ご注文は", source="voice").get_json()["impression"]["source"] == "voice"


def test_photo_is_stored_without_a_request_to_the_model(client, llm):
    data = _photo(client, note="poster").get_json()
    assert (data["session"]["name"], data["render"]["status"]) == ("New impression", "unread")
    assert (data["impression"]["text"], data["impression"]["note"]) == ("", "poster")
    assert client.get(data["render"]["image_url"]).data == PNG
    assert llm.calls == []


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "Please add either an image or a text."),
        ({"text": " \n", "note": "x"}, "Please add either an image or a text."),
        ({"text": "あ" * (MAX_TEXT_LENGTH + 1)}, f"The text must not be longer than {MAX_TEXT_LENGTH} characters."),
        (
            {"text": "あ", "note": "x" * (api.MAX_NOTE_LENGTH + 1)},
            f"The note must not be longer than {api.MAX_NOTE_LENGTH} characters.",
        ),
        ({"text": "あ", "source": "photo"}, "The source must be one of: text, voice."),
    ],
)
def test_invalid_input_is_not_stored(client, fields, message):
    response = _add(client, **fields)
    assert (response.status_code, response.get_json()["error"]) == (400, message)
    assert _all(client) == []


def test_longest_input(client):
    response = _add(client, text="あ" * MAX_TEXT_LENGTH, note="x" * api.MAX_NOTE_LENGTH)
    assert response.status_code == 201


def test_invalid_photo_is_not_stored(client):
    assert _photo(client, b"<script>").status_code == 400
    assert _photo(client, text="あ").status_code == 400
    assert _all(client) == []


def test_nothing_is_stored_if_the_content_fails(client, monkeypatch):
    def fail(*_args):
        raise RuntimeError("disk full")

    monkeypatch.setattr("jl_teacher.services.impressions.renders.add_image", fail)
    assert _photo(client).status_code == 500
    assert _all(client) == []


def test_change(client):
    session_id = _add(client, text="おさきに").get_json()["session"]["id"]
    address = f"/api/sessions/{session_id}/impression"
    data = client.patch(address, json={"text": "お先に", "note": "office"}).get_json()
    assert (data["session"]["name"], data["impression"]["revision"]) == ("お先に", 2)
    assert (data["impression"]["text"], data["impression"]["note"]) == ("お先に", "office")
    assert client.patch(address, json={"note": "office"}).get_json() == data
    assert client.patch(address, json={"note": ""}).get_json()["impression"]["text"] == "お先に"


def test_name_of_the_user_is_kept(client):
    session_id = _add(client, text="おさきに").get_json()["session"]["id"]
    client.patch(f"/api/sessions/{session_id}", json={"name": "Mine"})
    data = client.patch(f"/api/sessions/{session_id}/impression", json={"text": "お先に"}).get_json()
    assert data["session"]["name"] == "Mine"


@pytest.mark.parametrize(
    "body", [{"text": " "}, {"text": 5}, {"text": None}, {"note": "x" * (api.MAX_NOTE_LENGTH + 1)}]
)
def test_invalid_change(client, body):
    session_id = _add(client, text="おさきに").get_json()["session"]["id"]
    assert client.patch(f"/api/sessions/{session_id}/impression", json=body).status_code == 400
    assert _all(client)[0]["impression"]["revision"] == 1


def test_only_the_note_of_an_unread_photo_can_be_changed(client):
    address = f"/api/sessions/{_photo(client).get_json()['session']['id']}/impression"
    assert client.patch(address, json={"text": "駅"}).status_code == 400
    assert client.patch(address, json={"note": "station"}).get_json()["impression"]["note"] == "station"


def test_practise_again_and_delete(client):
    session_id = _add(client, text="お先に").get_json()["session"]["id"]
    data = client.post(f"/api/sessions/{session_id}/impression/again").get_json()
    assert (data["impression"]["text"], data["impression"]["revision"]) == ("お先に", 2)
    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    assert _all(client) == []


def test_other_sessions_are_no_impressions(client):
    ids = [client.post("/api/sessions", json={"kind": kind}).get_json()["session"]["id"] for kind in FUNCTIONS]
    for session_id in [*ids, 99]:
        assert client.patch(f"/api/sessions/{session_id}/impression", json={}).status_code == 404
        assert client.post(f"/api/sessions/{session_id}/impression/again").status_code == 404
    assert client.post("/api/sessions", json={"kind": "impression"}).status_code == 400


def test_impressions_take_no_questions(client):
    session_id = _add(client, text="お先に").get_json()["session"]["id"]
    assert client.post(f"/api/sessions/{session_id}/messages", data={"content": "?"}).status_code == 404


@pytest.mark.parametrize("path", ["", "/again"])
def test_change_waits_for_another_change(client, settings, monkeypatch, path):
    """The impression is read after other connections have finished writing, so that nothing is overwritten."""
    session_id = _add(client, text="おさきに").get_json()["session"]["id"]

    def change_before(conn):
        with closing(connect(settings.db_path)) as other:
            other.execute("UPDATE impressions SET text = 'お先に'")
            other.commit()
        return transaction(conn)

    monkeypatch.setattr(api, "transaction", change_before)
    address = f"/api/sessions/{session_id}/impression{path}"
    data = (client.post(address) if path else client.patch(address, json={"note": "office"})).get_json()
    assert (data["impression"]["text"], data["impression"]["revision"]) == ("お先に", 2)


def _reading(client, session_id, **kwargs):
    return client.post(f"/api/sessions/{session_id}/impression/reading", **kwargs)


def test_read_a_photo(client, llm):
    session_id = _photo(client).get_json()["session"]["id"]
    data = _reading(client, session_id).get_json()
    assert (data["render"]["status"], data["session"]["name"]) == ("read", "夏祭りのポスター")
    assert data["impression"]["text"] == "なつまつり\n8月3日"
    assert _reading(client, session_id).get_json() == data
    assert llm.kinds() == ["parse:PhotoReading"]


def test_failed_reading_can_be_repeated(client, llm):
    session_id = _photo(client).get_json()["session"]["id"]
    llm.fail = {"PhotoReading"}
    assert _reading(client, session_id).status_code == 502
    assert _all(client)[0]["render"]["status"] == "unread"
    llm.fail = set()
    assert _reading(client, session_id).status_code == 200


def test_unusable_reading_concerns_only_this_photo(client, llm):
    llm.responses[PhotoReading] = lambda: photo_reading(lines=[], content="")
    answer = _reading(client, _photo(client).get_json()["session"]["id"])
    assert (answer.status_code, answer.get_json()["error"]) == (422, UNUSABLE)


def test_cancelled_reading_is_not_stored(client, llm):
    def cancel():
        client.application.test_client().post("/api/requests/r1/cancel")
        return photo_reading()

    llm.responses[PhotoReading] = cancel
    session_id = _photo(client).get_json()["session"]["id"]
    assert _reading(client, session_id, headers={"X-Request-Id": "r1"}).status_code == 409
    assert _all(client)[0]["render"]["status"] == "unread"


def test_reading_a_text_changes_nothing(client, llm):
    data = _add(client, text="お先に").get_json()
    assert _reading(client, data["session"]["id"]).get_json() == data
    assert llm.calls == []


def test_photos_are_read_before_a_learning_focus(client, llm):
    _photo(client)
    client.post("/api/focus")
    assert llm.kinds()[0] == "parse:PhotoReading"
    assert _all(client)[0]["render"]["status"] == "read"
