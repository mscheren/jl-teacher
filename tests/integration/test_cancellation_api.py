"""Cancelling a request while the model works on it. The tests cancel from within the fake model."""

import io
import json

import httpx2
import pytest

from jl_teacher import create_app
from jl_teacher.llm.client import OpenAICompatibleClient
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.llm.schemas.correction import Correction
from jl_teacher.llm.schemas.kanji import KanjiRecognition, SessionTitle
from jl_teacher.llm.schemas.summary import ConversationSummary
from jl_teacher.llm.transport import Endpoint
from jl_teacher.web.cancellation import CANCELLED, EXTENSION_KEY, REQUEST_ID_HEADER
from tests.fakes import FIRST_PIECE, LEARNER_TEXT, PNG, conversation_summary

HEADERS = {REQUEST_ID_HEADER: "request-1"}


@pytest.fixture
def cancel(app):
    """Cancel the request. Not through the API, because a test client within a request shares its connection."""
    return lambda: app.extensions[EXTENSION_KEY].cancel("request-1")


def _create(client, kind: str) -> str:
    return f"/api/sessions/{client.post('/api/sessions', json={'kind': kind}).get_json()['session']['id']}"


def _upload(client, session: str, **options):
    data = {"image": (io.BytesIO(PNG), "img.png")}
    return client.post(f"{session}/render", data=data, content_type="multipart/form-data", **options)


def _correct(client, session: str, **options):
    return client.post(f"{session}/correction", json={"text": LEARNER_TEXT}, **options)


def _say(client, session: str, **options):
    return client.post(f"{session}/turns", json={"text": "注文お願いします。"}, **options)


def _ask(client, session: str, **options) -> list[dict]:
    response = client.post(f"{session}/messages", data={"content": "Why?"}, **options)
    return [json.loads(line) for line in response.get_data(as_text=True).splitlines()]


@pytest.mark.parametrize(
    ("kind", "schema", "send"),
    [
        ("kanji", KanjiRecognition, _upload),
        ("correction", Correction, _correct),
        ("conversation", ConversationTurn, _say),
    ],
)
def test_cancelled_result_is_not_stored(client, llm, cancel, kind, schema, send):
    session = _create(client, kind)
    before = client.get(session).get_json()
    respond = llm.responses[schema]
    llm.responses[schema] = lambda: (cancel(), respond())[1]
    response = send(client, session, headers=HEADERS)
    assert (response.status_code, response.get_json()) == (409, {"error": str(CANCELLED)})
    assert client.get(session).get_json() == before

    llm.responses[schema] = respond
    assert send(client, session, headers={REQUEST_ID_HEADER: "request-2"}).status_code == 200
    assert client.post("/api/requests/request-2/cancel").get_json() == {"cancelled": False}
    assert client.get(session).get_json() != before


def test_cancelled_while_the_request_is_adapted_to_the_model(settings):
    """The first request is rejected because of a parameter, the user cancels, and the second one succeeds."""
    answer = ConversationTurn(understood=True, scenario="店", learner_role="客", partner_role="店員", reply="はい。")
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            app.extensions[EXTENSION_KEY].cancel("request-1")
            return httpx2.Response(400, json={"error": {"message": "temperature is not supported"}})
        return httpx2.Response(200, json={"choices": [{"message": {"content": answer.model_dump_json()}}]})

    endpoint = Endpoint("Example", "https://example.com/", {})
    app = create_app(settings, OpenAICompatibleClient(endpoint, httpx2.MockTransport(handle)))
    client = app.test_client()
    session = _create(client, "conversation")
    before = client.get(session).get_json()
    assert _say(client, session, headers=HEADERS).status_code == 409
    assert ("temperature" in requests[0], "temperature" in requests[1]) == (True, False)
    assert client.get(session).get_json() == before


def test_request_cancelled_before_it_arrives(client, llm):
    session = _create(client, "correction")
    assert client.post("/api/requests/request-1/cancel").get_json() == {"cancelled": True}
    assert _correct(client, session, headers=HEADERS).status_code == 502
    assert llm.calls == []


def test_no_second_request_to_the_model(client, llm, cancel):
    session = _create(client, "conversation")
    respond = llm.responses[ConversationTurn]
    llm.responses[ConversationTurn] = lambda: (cancel(), respond().model_copy(update={"reply": "Not Japanese"}))[1]
    assert _say(client, session, headers=HEADERS).status_code == 502
    assert len(llm.calls) == 1


def test_cancelled_answer_stops_and_is_not_stored(client, llm, cancel, monkeypatch):
    session = _create(client, "kanji")
    received = []

    def stream(*_args):
        for piece in (FIRST_PIECE, "二つ ", "三つ"):
            if received:
                cancel()
            received.append(piece)
            yield piece

    monkeypatch.setattr(llm, "stream", stream)
    events = _ask(client, session, headers=HEADERS)
    assert [event["type"] for event in events] == ["user", "delta", "error"]
    assert events[-1]["message"] == str(CANCELLED)
    assert received == [FIRST_PIECE, "二つ "]
    assert [message["role"] for message in client.get(session).get_json()["messages"]] == ["user"]


def test_answer_cancelled_at_its_end(client, llm, cancel, monkeypatch):
    session = _create(client, "kanji")

    def stream(*_args):
        yield "Complete"
        cancel()

    monkeypatch.setattr(llm, "stream", stream)
    assert _ask(client, session, headers=HEADERS)[-1] == {"type": "error", "message": str(CANCELLED)}
    assert len(client.get(session).get_json()["messages"]) == 1


def test_stored_answer_cannot_be_cancelled(client, llm, cancel):
    session = _create(client, "kanji")
    results = []
    llm.responses[SessionTitle] = lambda: (results.append(cancel()), SessionTitle(title="Name"))[1]
    events = _ask(client, session, headers=HEADERS)
    assert results == [False]
    assert events[-1]["type"] == "done"
    assert events[-1]["session"]["name"] == "Name"


def test_cancelled_summary_is_not_stored(client, llm, cancel):
    session = _create(client, "conversation")
    before = _say(client, session).get_json()

    def respond():
        assert cancel()
        return conversation_summary(corrections=[])

    llm.responses[ConversationSummary] = respond
    response = client.post(f"{session}/summary", headers=HEADERS)
    assert (response.status_code, response.get_json()) == (409, {"error": str(CANCELLED)})
    assert client.get(session).get_json() == before
