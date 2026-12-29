"""Answer Assistant through the Flask API with the fake clients."""

import pytest

from jl_teacher.llm.schemas.suggestions import AnswerSuggestions
from jl_teacher.web.cancellation import REQUEST_ID_HEADER
from jl_teacher.web.conversation import MAX_TURN_LENGTH
from tests.fakes import SUGGESTED, UNAVAILABLE, answer_suggestions


@pytest.fixture
def session_id(client) -> int:
    session_id = client.post("/api/sessions", json={"kind": "conversation"}).get_json()["session"]["id"]
    client.post(f"/api/sessions/{session_id}/turns", json={"text": "友達と駅に会う。"})
    return session_id


def _suggest(client, headers=None, **body):
    return client.post("/api/suggestions", json={"kind": "describe", "text": "One ramen"} | body, headers=headers)


def test_suggestions_store_nothing(client, session_id):
    before = client.get(f"/api/sessions/{session_id}").get_json()
    answer = _suggest(client, session_id=session_id).get_json()
    assert [item["sentence"] for item in answer["suggestions"]] == SUGGESTED
    assert client.get(f"/api/sessions/{session_id}").get_json() == before


def test_start_page_creates_no_session(client):
    assert _suggest(client, session_id=None).status_code == 200
    assert client.get("/api/sessions?kind=conversation").get_json()["sessions"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"text": " "},
        {"text": None},
        {"text": "あ" * (MAX_TURN_LENGTH + 1)},
        {"kind": "other"},
        {"kind": ["describe"]},
        {"session_id": "1"},
        {"session_id": True},
    ],
)
def test_invalid_request(client, llm, body):
    assert _suggest(client, **body).status_code == 400
    assert llm.calls == []


@pytest.mark.parametrize("kind", ["ideas", "not_understood"])
def test_other_kinds_need_no_text(client, session_id, kind):
    assert _suggest(client, session_id=session_id, kind=kind, text="").status_code == 200


def test_only_for_conversations(client):
    kanji = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]["id"]
    assert _suggest(client, session_id=kanji).status_code == 404
    assert _suggest(client, session_id=999).status_code == 404


def test_errors(client, session_id, llm):
    llm.responses[AnswerSuggestions] = lambda: answer_suggestions(understood=False)
    assert _suggest(client, session_id=session_id).status_code == 422
    llm.fail.add("AnswerSuggestions")
    response = _suggest(client, session_id=session_id)
    assert (response.status_code, response.get_json()) == (502, {"error": UNAVAILABLE})
    assert client.post(f"/api/sessions/{session_id}/summary").status_code == 200
    assert _suggest(client, session_id=session_id).status_code == 409


def test_cancelled_request_sends_nothing(client, llm):
    client.post("/api/requests/abc/cancel")
    assert _suggest(client, headers={REQUEST_ID_HEADER: "abc"}).status_code == 502
    assert llm.calls == []
