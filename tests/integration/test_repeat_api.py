"""Requesting the answer to a stored question again, also while the first request is still running."""

import io
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from jl_teacher.web.chat import CHAT_CHANGED
from tests.fakes import JAPANESE_ANSWER, LEARNER_TEXT, PNG

QUESTION = "What does 駅 mean?"
CHANGED = {"type": "error", "message": str(CHAT_CHANGED)}


@pytest.fixture
def session(client) -> str:
    """Address of a Kanji session."""
    return _create(client, "kanji")


def _create(client, kind: str) -> str:
    return f"/api/sessions/{client.post('/api/sessions', json={'kind': kind}).get_json()['session']['id']}"


def _events(response) -> list[dict]:
    return [json.loads(line) for line in response.get_data(as_text=True).splitlines()]


def _ask(client, session: str, content: str = QUESTION, images=()) -> list[dict]:
    data = {"content": content, "images": [(io.BytesIO(image), "x.png") for image in images]}
    return _events(client.post(f"{session}/messages", data=data, content_type="multipart/form-data"))


def _repeat(client, session: str, message_id: int = 1):
    return client.post(f"{session}/messages/{message_id}/answer")


def _history(client, session: str) -> list[tuple[str, str]]:
    return [(message["role"], message["content"]) for message in client.get(session).get_json()["messages"]]


@pytest.fixture
def during_the_answer(llm, monkeypatch):
    """Send another request while the model answers the next one. In a thread, because contexts belong to a thread."""

    def prepare(send) -> None:
        stream = llm.stream

        def interrupted(*args):
            monkeypatch.setattr(llm, "stream", stream)
            with ThreadPoolExecutor() as pool:
                pool.submit(send).result(timeout=10)
            yield "Late answer"

        monkeypatch.setattr(llm, "stream", interrupted)

    return prepare


def test_failed_question_is_answered(client, llm, session):
    llm.fail.add("stream")
    assert _ask(client, session, images=[PNG])[-1]["type"] == "error"
    before = client.get(session).get_json()
    question = before["messages"]
    llm.fail.clear()
    response = _repeat(client, session)
    events = _events(response)
    assert response.mimetype == "application/x-ndjson"
    assert events[0] == {"type": "user", "message": question[0], "session": before["session"]}
    assert events[-1]["type"] == "done"
    assert events[-1]["session"]["name"] == "Kanji questions"
    assert client.get(session).get_json()["messages"] == [*question, events[-1]["message"]]
    (_, first), (_, second), _ = llm.calls
    assert first == second


def test_question_about_a_correction(client, llm):
    session = _create(client, "correction")
    client.post(f"{session}/correction", json={"text": LEARNER_TEXT})
    llm.fail.add("stream")
    _ask(client, session, "Why に?")
    llm.fail.clear()
    llm.stream_text = JAPANESE_ANSWER
    assert _events(_repeat(client, session))[-1]["type"] == "done"
    assert _history(client, session) == [("user", "Why に?"), ("assistant", JAPANESE_ANSWER)]


def test_only_the_last_message_without_an_answer(client, llm, session):
    llm.fail.add("stream")
    _ask(client, session)  # message 1, without an answer
    llm.fail.clear()
    _ask(client, session)  # messages 2 and 3
    before, calls = _history(client, session), len(llm.calls)
    for message_id in (1, 2, 3, 4):
        response = _repeat(client, session, message_id)
        assert (response.status_code, response.get_json()) == (409, {"error": str(CHAT_CHANGED)})
    assert _repeat(client, _create(client, "kanji")).status_code == 409
    assert (_history(client, session), len(llm.calls)) == (before, calls)


def test_conversations_have_no_questions(client):
    session = _create(client, "conversation")
    client.post(f"{session}/turns", json={"text": "注文お願いします。"})
    assert _repeat(client, session).status_code == 404


@pytest.mark.parametrize("first", ["question", "repetition"])
def test_first_of_two_answers_is_stored(app, client, llm, session, during_the_answer, first):
    if first == "repetition":
        llm.fail.add("stream")
        _ask(client, session)
        llm.fail.clear()
    during_the_answer(lambda: _repeat(app.test_client(), session).get_data())
    events = _ask(client, session) if first == "question" else _events(_repeat(client, session))
    assert events[-1] == CHANGED
    assert _history(client, session) == [("user", QUESTION), ("assistant", llm.stream_text)]


def test_answers_to_two_questions_are_stored(app, client, llm, session, during_the_answer):
    during_the_answer(lambda: _ask(app.test_client(), session, "Second"))
    assert _ask(client, session, "First")[-1]["type"] == "done"
    assert _history(client, session) == [
        ("user", "First"),
        ("user", "Second"),
        ("assistant", llm.stream_text),
        ("assistant", "Late answer"),
    ]
