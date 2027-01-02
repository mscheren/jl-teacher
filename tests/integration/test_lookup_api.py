"""Dictionary assistant through the Flask API with the fake clients."""

import io
import json
from dataclasses import replace

import pytest

from jl_teacher import config
from jl_teacher.catalogue import Text
from jl_teacher.levels import PROFILES
from jl_teacher.llm.schemas.lookup import Lookup, TranslatedLookup, TranslatedWord
from jl_teacher.repository.learning import recent_facts
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.lookup import NOT_FOUND
from jl_teacher.web.lookup import MAX_QUERY_LENGTH
from tests.fakes import JAPANESE_ANSWER, PNG, lookup_word


@pytest.fixture
def session_id(client) -> int:
    return client.post("/api/sessions", json={"kind": "dictionary"}).get_json()["session"]["id"]


def _search(client, session_id, text="a bar where you can eat"):
    return client.post(f"/api/sessions/{session_id}/lookup", json={"text": text})


def _ask(client, session_id, images=()):
    data = {"content": "What is the difference?", "images": [(io.BytesIO(image), "x.png") for image in images]}
    response = client.post(f"/api/sessions/{session_id}/messages", data=data, content_type="multipart/form-data")
    return response, [json.loads(line) for line in response.get_data(as_text=True).splitlines() if line]


def test_word_is_found_and_stored(client, session_id):
    assert client.get(f"/api/sessions/{session_id}").get_json()["lookup"] is None
    data = _search(client, session_id).get_json()
    assert data["lookup"]["query"] == "a bar where you can eat"
    assert [entry["term"] for entry in data["lookup"]["result"]["entries"]] == ["居酒屋", "推し活"]
    assert data["session"]["name"] == "居酒屋"
    assert client.get(f"/api/sessions/{session_id}").get_json() == data


@pytest.mark.parametrize(("explains_in_japanese", "count"), [(True, 0), (False, 2)])
def test_stored_help_in_another_language_depends_on_the_level(
    client, session_id, llm, monkeypatch, explains_in_japanese, count
):
    help_texts = {"explanation": "A bar that serves food.", "example_translation": "We had a drink."}
    word = TranslatedWord(**lookup_word().model_dump(), **help_texts)
    llm.responses[TranslatedLookup] = lambda: TranslatedLookup(is_understood=True, entries=[word])
    monkeypatch.setattr(config, "PROFILES", dict.fromkeys(PROFILES, PROFILES["N5"]))
    _search(client, session_id)
    profile = replace(PROFILES["N5"], explains_in_japanese=explains_in_japanese)
    monkeypatch.setattr(config, "PROFILES", dict.fromkeys(PROFILES, profile))
    [entry] = client.get(f"/api/sessions/{session_id}").get_json()["lookup"]["result"]["entries"]
    assert len(help_texts.keys() & entry.keys()) == count


def test_second_search_is_rejected(client, session_id, llm):
    _search(client, session_id)
    assert _search(client, session_id, "other").status_code == 409
    assert llm.kinds() == ["parse:Lookup"]


def test_search_stored_by_a_parallel_request_is_kept(client, session_id, monkeypatch):
    monkeypatch.setattr("jl_teacher.web.lookup.set_session_lookup", lambda *_args: False)
    assert _search(client, session_id).status_code == 409


def test_description_without_a_word(client, session_id, llm):
    llm.responses[Lookup] = lambda: Lookup(is_understood=False, entries=[])
    response = _search(client, session_id)
    assert (response.status_code, response.get_json()) == (422, {"error": str(NOT_FOUND)})
    data = client.get(f"/api/sessions/{session_id}").get_json()
    assert (data["lookup"], data["session"]["name"]) == (None, "New word")


@pytest.mark.parametrize("text", [None, "", " \n ", 5, "あ" * (MAX_QUERY_LENGTH + 1)])
def test_invalid_description(client, session_id, llm, text):
    assert _search(client, session_id, text).status_code == 400
    assert llm.calls == []


def test_failed_search_stores_nothing(client, session_id, llm):
    llm.fail.add("Lookup")
    assert _search(client, session_id).status_code == 502
    assert client.get(f"/api/sessions/{session_id}").get_json()["lookup"] is None


def test_only_dictionary_sessions_take_a_description(client):
    kanji = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]["id"]
    assert _search(client, kanji).status_code == 404
    assert _search(client, 999).status_code == 404


def test_question_about_the_word(client, session_id, llm):
    llm.stream_text = JAPANESE_ANSWER
    _search(client, session_id)
    _, events = _ask(client, session_id)
    assert events[-1]["message"]["content"] == JAPANESE_ANSWER
    assert "居酒屋" in llm.calls[-1][1][0]["content"]


def test_answer_in_another_language_is_an_error(client, llm, session_id):
    llm.stream_text = "This is an answer."
    _search(client, session_id)
    _, events = _ask(client, session_id)
    assert [event["type"] for event in events] == ["user", "error"]


def test_question_needs_a_word_and_takes_no_images(client, session_id):
    response, _ = _ask(client, session_id)
    assert (response.status_code, response.get_json()["error"]) == (400, str(Text("dictionary.missing")))
    _search(client, session_id)
    response, _ = _ask(client, session_id, [PNG])
    assert (response.status_code, response.get_json()["error"]) == (400, str(Text("chat.no_images")))


def test_wrong_word(client, session_id, conn, llm):
    address = f"/api/sessions/{session_id}/lookup/entries"
    assert client.put(f"{address}/0", json={"is_rejected": True}).status_code == 404  # without a search
    before = _search(client, session_id).get_json()
    marked = client.put(f"{address}/0", json={"is_rejected": True}).get_json()
    assert [entry.get("is_rejected", False) for entry in marked["lookup"]["result"]["entries"]] == [True, False]
    assert marked["session"]["name"] == "推し活"
    [facts] = recent_facts(conn, "2000-01-01 00:00:00", [Kind.DICTIONARY])
    assert facts["word"]["term"] == "推し活"
    llm.stream_text = JAPANESE_ANSWER
    _ask(client, session_id)
    assert llm.calls[-1][1][0]["content"].count('"is_rejected": true') == 1
    assert client.put(f"{address}/1", json={"is_rejected": True}).get_json()["session"]["name"] == "推し活"
    [facts] = recent_facts(conn, "2000-01-01 00:00:00", [Kind.DICTIONARY])
    assert facts["word"] is None
    assert client.put(f"{address}/2", json={"is_rejected": True}).status_code == 404
    for index in (0, 1):
        after = client.put(f"{address}/{index}", json={"is_rejected": False}).get_json()
    assert after["lookup"] == before["lookup"] and after["session"]["name"] == "居酒屋"


def test_name_of_the_learner_is_kept(client, session_id):
    _search(client, session_id)
    client.patch(f"/api/sessions/{session_id}", json={"name": "Mine"})
    marked = client.put(f"/api/sessions/{session_id}/lookup/entries/0", json={"is_rejected": True}).get_json()
    assert marked["session"]["name"] == "Mine"
