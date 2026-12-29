"""Text correction through the Flask API with the fake LLM client."""

import io
import json

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.llm.schemas.correction import Correction
from jl_teacher.services.correction import NOT_JAPANESE
from jl_teacher.services.questions import WRONG_LANGUAGE
from jl_teacher.web.correction import MAX_TEXT_LENGTH
from tests.fakes import JAPANESE_ANSWER, LEARNER_TEXT, PNG, UNAVAILABLE, not_japanese


@pytest.fixture
def session_id(client) -> int:
    return client.post("/api/sessions", json={"kind": "correction"}).get_json()["session"]["id"]


def _correct(client, session_id, text=LEARNER_TEXT):
    return client.post(f"/api/sessions/{session_id}/correction", json={"text": text})


def _ask(client, session_id, content="Why に?", images=()):
    data = {"content": content, "images": [(io.BytesIO(image), "x.png") for image in images]}
    response = client.post(f"/api/sessions/{session_id}/messages", data=data, content_type="multipart/form-data")
    return response, [json.loads(line) for line in response.get_data(as_text=True).splitlines() if line]


def test_text_is_corrected_and_stored(client, session_id):
    assert client.get(f"/api/sessions/{session_id}").get_json()["correction"] is None
    data = _correct(client, session_id).get_json()
    assert [s["kind"] for s in data["correction"]["segments"]].count("error") == 2
    assert data["correction"]["summary"] == "助詞と動詞の形を直しました。"
    assert data["session"]["name"].startswith("昨日学校行かないでした。")
    assert client.get(f"/api/sessions/{session_id}").get_json() == data


def test_second_text_is_rejected(client, session_id, llm):
    _correct(client, session_id)
    assert _correct(client, session_id, "はい").status_code == 409
    assert llm.kinds() == ["parse:Correction"]


def test_text_stored_by_a_parallel_request_is_kept(client, session_id, monkeypatch):
    monkeypatch.setattr("jl_teacher.web.correction.set_session_correction", lambda *_args: False)
    assert _correct(client, session_id).status_code == 409


def test_text_that_is_not_japanese(client, session_id, llm):
    llm.responses[Correction] = not_japanese
    for text in ("Hello", "今天天气很好"):
        response = _correct(client, session_id, text)
        assert response.status_code == 422
        assert response.get_json() == {"error": str(NOT_JAPANESE)}
    data = client.get(f"/api/sessions/{session_id}").get_json()
    assert (data["correction"], data["session"]["name"]) == (None, "New analysis")


@pytest.mark.parametrize("text", [None, "", " \n ", 5, "あ" * (MAX_TEXT_LENGTH + 1)])
def test_invalid_text(client, session_id, llm, text):
    assert _correct(client, session_id, text).status_code == 400
    assert llm.calls == []


def test_failed_correction_stores_nothing(client, session_id, llm):
    llm.fail.add("Correction")
    response = _correct(client, session_id)
    assert response.status_code == 502
    assert response.get_json()["error"] == UNAVAILABLE
    assert client.get(f"/api/sessions/{session_id}").get_json()["correction"] is None


def test_only_correction_sessions_take_a_text(client):
    kanji = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]["id"]
    assert _correct(client, kanji).status_code == 404
    assert _correct(client, 999).status_code == 404


def test_question_about_the_correction(client, session_id, llm):
    llm.stream_text = JAPANESE_ANSWER
    _correct(client, session_id)
    _, events = _ask(client, session_id)
    assert "".join(e["text"] for e in events if e["type"] == "delta") == JAPANESE_ANSWER
    assert events[-1]["message"]["content"] == JAPANESE_ANSWER
    assert llm.kinds() == ["parse:Correction", "stream"]


def test_answer_in_another_language_is_an_error(client, llm, session_id):
    llm.stream_text = "This is an answer."
    _correct(client, session_id)
    _, events = _ask(client, session_id)
    assert [e["type"] for e in events] == ["user", "error"]
    assert events[-1]["message"] == str(WRONG_LANGUAGE)


def test_question_needs_a_corrected_text_and_takes_no_images(client, session_id):
    response, _ = _ask(client, session_id)
    assert (response.status_code, response.get_json()["error"]) == (400, str(Text("correction.missing")))
    _correct(client, session_id)
    response, _ = _ask(client, session_id, images=[PNG])
    assert (response.status_code, response.get_json()["error"]) == (400, str(Text("chat.no_images")))
