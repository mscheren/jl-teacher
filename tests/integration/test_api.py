"""End-to-end flows through the Flask API with the fake LLM client."""

import io
import json

import pytest

from jl_teacher import MAX_ATTACHMENTS
from jl_teacher.catalogue import Text
from jl_teacher.llm.schemas.kanji import KanjiRecognition, SessionTitle
from jl_teacher.repository import messages, sessions
from jl_teacher.repository.sessions import FUNCTIONS, MAX_NAME_LENGTH, Kind
from jl_teacher.services.titles import PLACEHOLDER_NAMES
from jl_teacher.web.chat import MAX_MESSAGE_LENGTH
from jl_teacher.web.responses import SESSION_NOT_FOUND
from jl_teacher.web.sessions import UNKNOWN_KIND
from tests.fakes import JPEG, PNG, STREAMED_ANSWER, UNAVAILABLE, no_kanji_recognition


def _create(client, kind="kanji") -> int:
    response = client.post("/api/sessions", json={"kind": kind})
    assert response.status_code == 201
    return response.get_json()["session"]["id"]


def _upload(client, session_id, data=PNG):
    return client.post(
        f"/api/sessions/{session_id}/render",
        data={"image": (io.BytesIO(data), "img.png")},
        content_type="multipart/form-data",
    )


def _chat(client, session_id, content="", images=()):
    data = {"content": content, "images": [(io.BytesIO(img), f"{i}.png") for i, img in enumerate(images)]}
    response = client.post(f"/api/sessions/{session_id}/messages", data=data, content_type="multipart/form-data")
    return response, [json.loads(line) for line in response.get_data(as_text=True).splitlines() if line]


def test_index_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"JL Teacher" in response.data


def test_favicon(client):
    assert b'href="/static/favicon.svg"' in client.get("/").data
    response = client.get("/static/favicon.svg")
    assert response.status_code == 200
    assert response.mimetype == "image/svg+xml"


def test_session_crud(client):
    session_id = _create(client)
    assert client.get("/api/sessions?kind=kanji").get_json()["sessions"][0]["name"] == str(
        PLACEHOLDER_NAMES[Kind.KANJI]
    )

    response = client.patch(f"/api/sessions/{session_id}", json={"name": "  My   session "})
    assert response.get_json()["session"]["name"] == "My session"
    assert client.patch(f"/api/sessions/{session_id}", json={"name": " "}).status_code == 400
    assert client.patch(f"/api/sessions/{session_id}", data="nope").status_code == 400

    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    assert client.get(f"/api/sessions/{session_id}").status_code == 404
    assert client.get(f"/api/sessions/{session_id}").get_json() == {"error": str(SESSION_NOT_FOUND)}


def test_sessions_are_separated_by_kind(client):
    ids = {kind: _create(client, kind) for kind in FUNCTIONS}
    for kind, session_id in ids.items():
        listed = client.get(f"/api/sessions?kind={kind}").get_json()["sessions"]
        assert [(s["id"], s["kind"], s["name"]) for s in listed] == [(session_id, kind, str(PLACEHOLDER_NAMES[kind]))]
        assert ("render" in client.get(f"/api/sessions/{session_id}").get_json()) == (kind == Kind.KANJI)


@pytest.mark.parametrize("body", [None, {}, {"kind": "other"}, {"kind": ["kanji"]}, {"kind": 1}, ["kanji"]])
def test_create_without_valid_kind(client, body):
    response = client.post("/api/sessions", json=body)
    assert response.status_code == 400
    assert response.get_json() == {"error": str(UNKNOWN_KIND)}


@pytest.mark.parametrize("query", ["", "?kind=", "?kind=other"])
def test_list_without_valid_kind(client, query):
    assert client.get(f"/api/sessions{query}").status_code == 400


@pytest.mark.parametrize("kind", ["correction", "conversation", "dictionary"])
def test_kanji_endpoints_reject_sessions_of_other_functions(client, llm, kind):
    session_id = _create(client, kind)
    assert _upload(client, session_id).status_code == 404
    assert _chat(client, session_id, "Hello")[0].status_code == (404 if kind == "conversation" else 400)
    assert llm.calls == []


def test_render_upload_renders_kanji_and_infers_name(client, llm):
    session_id = _create(client)
    data = _upload(client, session_id).get_json()
    render = data["render"]
    assert render["status"] == "kanji"
    assert render["lines"][0][0] == {"text": "日本語", "reading": "ニホンゴ"}
    assert set(render["kanji"]) == {"日", "本", "語", "勉"}
    assert render["kanji"]["日"]["source"] == "dictionary"
    assert render["kanji"]["語"]["source"] == "model"
    assert data["session"]["name"] == "日本語を勉強します。"
    assert data["session"]["kind"] == "kanji"

    image = client.get(render["image_url"])
    assert image.data == PNG
    assert image.mimetype == "image/png"
    assert image.headers["X-Content-Type-Options"] == "nosniff"
    assert llm.kinds() == ["parse:KanjiRecognition"]


def test_same_image_is_recognized_again_in_another_session(client, llm):
    _upload(client, _create(client))
    _upload(client, _create(client))
    assert llm.kinds() == ["parse:KanjiRecognition", "parse:KanjiRecognition"]


def test_same_image_in_same_session_is_recognized_again(client, llm):
    session_id = _create(client)
    assert _upload(client, session_id).get_json()["render"]["status"] == "kanji"
    llm.responses[KanjiRecognition] = no_kanji_recognition
    assert _upload(client, session_id).get_json()["render"]["status"] == "no_kanji"


def test_failed_recognition_keeps_the_result(client, llm):
    session_id = _create(client)
    render = _upload(client, session_id).get_json()["render"]
    llm.fail.add("KanjiRecognition")
    assert _upload(client, session_id).status_code == 502
    assert client.get(f"/api/sessions/{session_id}").get_json()["render"] == render


def test_no_kanji_render(client, llm):
    llm.responses[KanjiRecognition] = no_kanji_recognition
    session_id = _create(client)
    render = _upload(client, session_id).get_json()["render"]
    assert render["status"] == "no_kanji"


def test_replacing_render_keeps_one_render_and_user_name(client):
    session_id = _create(client)
    client.patch(f"/api/sessions/{session_id}", json={"name": "Mine"})
    first = _upload(client, session_id).get_json()["render"]["image_url"]
    data = _upload(client, session_id, JPEG).get_json()
    assert data["session"]["name"] == "Mine"
    assert data["render"]["image_url"] != first
    assert client.get(first).status_code == 404


def test_render_upload_errors(client, llm):
    session_id = _create(client)
    assert client.post(f"/api/sessions/{session_id}/render").get_json() == {"error": str(Text("image.missing"))}
    response = _upload(client, session_id, b"GIF89a not supported")
    assert response.status_code == 400
    assert response.get_json()["error"] == str(Text("image.unsupported"))
    assert _upload(client, session_id, PNG + b"0" * 2 * 1024 * 1024).status_code in (400, 413)
    assert _upload(client, 999).status_code == 404

    llm.fail.add("KanjiRecognition")
    response = _upload(client, session_id)
    assert response.status_code == 502
    assert response.get_json()["error"] == UNAVAILABLE
    assert client.get(f"/api/sessions/{session_id}").get_json()["render"] is None


def test_image_is_cached_until_the_address_has_another_content(client):
    session_id = _create(client)
    response = client.get(_upload(client, session_id).get_json()["render"]["image_url"])
    assert response.headers["Cache-Control"] == "private, no-cache"
    again = client.get(response.request.path, headers={"If-None-Match": response.headers["ETag"]})
    assert (again.status_code, again.data) == (304, b"")


def test_image_of_other_session_is_not_served(client):
    session_a, session_b = _create(client), _create(client)
    url = _upload(client, session_a).get_json()["render"]["image_url"]
    image_id = url.rsplit("/", 1)[1]
    assert client.get(f"/api/sessions/{session_b}/images/{image_id}").status_code == 404


def test_chat_streams_answer_and_infers_name(client, llm):
    session_id = _create(client)
    response, events = _chat(client, session_id, "What does 駅 mean?", images=[PNG])
    assert response.mimetype == "application/x-ndjson"
    assert events[0]["type"] == "user"
    assert events[0]["message"]["content"] == "What does 駅 mean?"
    assert len(events[0]["message"]["images"]) == 1
    assert "".join(e["text"] for e in events if e["type"] == "delta") == STREAMED_ANSWER
    done = events[-1]
    assert done["type"] == "done"
    assert done["message"]["role"] == "assistant"
    assert done["session"]["name"] == "Kanji questions"

    history = client.get(f"/api/sessions/{session_id}").get_json()["messages"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert client.get(history[0]["images"][0]).data == PNG
    assert llm.kinds() == ["stream", "parse:SessionTitle"]


def test_chat_after_render_does_not_rename(client, llm):
    session_id = _create(client)
    _upload(client, session_id)
    _, events = _chat(client, session_id, "Explain 勉強")
    assert events[-1]["session"]["name"] == "日本語を勉強します。"
    assert "parse:SessionTitle" not in llm.kinds()


@pytest.mark.parametrize(("length", "status"), [(MAX_NAME_LENGTH, 200), (MAX_NAME_LENGTH + 1, 400)])
def test_length_of_a_name(client, length, status):
    response = client.patch(f"/api/sessions/{_create(client)}", json={"name": "x" * length})
    assert response.status_code == status


def test_largest_chat_message(client):
    response, _ = _chat(client, _create(client), "x" * MAX_MESSAGE_LENGTH, images=[PNG] * MAX_ATTACHMENTS)
    assert response.status_code == 200


def test_chat_validation(client):
    session_id = _create(client)
    assert _chat(client, session_id, "  ")[0].status_code == 400
    assert _chat(client, session_id, "x" * (MAX_MESSAGE_LENGTH + 1))[0].status_code == 400
    assert _chat(client, session_id, "Hi", images=[PNG] * (MAX_ATTACHMENTS + 1))[0].status_code == 400
    assert _chat(client, session_id, "Hi", images=[b"nope"])[0].status_code == 400
    assert client.get(f"/api/sessions/{session_id}").get_json()["messages"] == []


def test_chat_error_keeps_user_message(client, llm):
    llm.fail.add("stream")
    session_id = _create(client)
    _, events = _chat(client, session_id, "Hello")
    assert [e["type"] for e in events] == ["user", "error"]
    assert [m["role"] for m in client.get(f"/api/sessions/{session_id}").get_json()["messages"]] == ["user"]


def test_chat_empty_answer_is_an_error(client, llm):
    llm.stream_text = "   "
    session_id = _create(client)
    _, events = _chat(client, session_id, "Hello")
    assert events[-1] == {"type": "error", "message": "The model returned an empty answer."}


def test_database_is_free_while_the_name_is_inferred(client, llm, conn):
    session_id = _create(client)
    conn.execute("PRAGMA busy_timeout = 0")  # fail at once if the database is locked
    stored = []

    def infer():
        stored.extend(message["role"] for message in messages.list_messages(conn, session_id))
        sessions.create_session(conn, Kind.CONVERSATION)
        conn.commit()
        return SessionTitle(title="Station")

    llm.responses[SessionTitle] = infer
    _, events = _chat(client, session_id, "What does 駅 mean?")
    assert stored == ["user", "assistant"]
    assert events[-1]["session"]["name"] == "Station"


def test_chat_without_an_inferred_name(client, llm):
    llm.fail = {"SessionTitle"}
    _, events = _chat(client, _create(client), "What does 駅 mean?")
    placeholder = str(PLACEHOLDER_NAMES[Kind.KANJI])
    assert [event["session"]["name"] for event in events if "session" in event] == [placeholder] * 2


@pytest.mark.parametrize("moment", ["answer", "name"])
def test_session_deleted_during_the_answer(client, llm, conn, monkeypatch, moment):
    session_id = _create(client)

    def delete():
        sessions.delete_session(conn, session_id)
        conn.commit()

    def stream(*_args):
        if moment == "answer":
            delete()
        yield STREAMED_ANSWER

    def infer():
        delete()
        return SessionTitle(title="Station")

    monkeypatch.setattr(llm, "stream", stream)
    llm.responses[SessionTitle] = infer
    _, events = _chat(client, session_id, "Hello")
    assert events[-1] == {"type": "error", "message": "Session not found."}
    assert messages.list_messages(conn, session_id) == []


def test_unexpected_error_returns_json(app, client, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("jl_teacher.web.sessions.session_repo.list_sessions", broken)
    response = client.get("/api/sessions?kind=kanji")
    assert response.status_code == 500
    assert response.get_json() == {"error": str(Text("error.unexpected"))}


def test_settings_link_leads_to_the_settings_page(client):
    assert '<a href="#/settings" class="button"' in client.get("/").get_data(as_text=True)
