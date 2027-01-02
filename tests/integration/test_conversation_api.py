"""Conversation and speech through the Flask API with the fake clients."""

import io
from dataclasses import replace

import pytest

from jl_teacher import config
from jl_teacher.catalogue import Text
from jl_teacher.levels import DEFAULT_LEVEL, PROFILES
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.llm.schemas.summary import ConversationSummary
from jl_teacher.repository.learning import has_only_rejected, recent_facts
from jl_teacher.repository.messages import NOT_UNDERSTOOD
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.suggestions import AMOUNT, MAX_SENTENCE_LENGTH
from jl_teacher.speech.synthesis import VOICES
from jl_teacher.web.conversation import MAX_TURN_LENGTH
from jl_teacher.web.responses import SESSION_NOT_FOUND
from jl_teacher.web.speech import NO_SPEECH, SAMPLE_TEXT
from tests.fakes import (
    ASKED,
    PARTNER_REPLY,
    SPOKEN_TEXT,
    SUMMARY_RESULT,
    UNAVAILABLE,
    WEBM,
    conversation_summary,
    conversation_turn,
    silence,
)

NANAMI, KEITA = (voice.id for voice in VOICES)


@pytest.fixture
def session_id(client) -> int:
    return client.post("/api/sessions", json={"kind": "conversation"}).get_json()["session"]["id"]


def _say(client, session_id, text="注文お願いします。"):
    return client.post(f"/api/sessions/{session_id}/turns", json={"text": text})


def _speech(client, session_id, message_id, voice=NANAMI, **headers):
    return client.get(f"/api/sessions/{session_id}/messages/{message_id}/speech?voice={voice}", headers=headers)


def test_turn_is_answered_and_stored(client, session_id):
    assert client.get(f"/api/sessions/{session_id}").get_json()["situation"] is None
    data = _say(client, session_id, " 注文お願いします。 ").get_json()
    assert [(m["role"], m["content"]) for m in data["messages"]] == [
        ("user", "注文お願いします。"),
        ("assistant", PARTNER_REPLY),
    ]
    assert data["situation"] == {"scenario": "ラーメン屋で食事する", "learner_role": "客", "partner_role": "店員"}
    assert data["session"]["name"] == "ラーメン屋で食事する"
    assert client.get(f"/api/sessions/{session_id}").get_json() == data


def test_other_language_is_answered_in_japanese(client, session_id, llm):
    data = _say(client, session_id, "Can you speak English?").get_json()
    assert data["messages"][-1]["content"] == NOT_UNDERSTOOD
    assert data["partner_line"] is None
    assert llm.calls == []


@pytest.mark.parametrize("text", [None, "", " \n ", 5, "あ" * (MAX_TURN_LENGTH + 1)])
def test_invalid_text(client, session_id, llm, text):
    assert _say(client, session_id, text).status_code == 400
    assert llm.calls == []


def test_longest_text(client, session_id):
    assert _say(client, session_id, "あ" * MAX_TURN_LENGTH).status_code == 200


def test_failed_turn_stores_nothing(client, session_id, llm):
    llm.fail.add("ConversationTurn")
    response = _say(client, session_id)
    assert response.status_code == 502
    assert response.get_json()["error"] == UNAVAILABLE
    assert client.get(f"/api/sessions/{session_id}").get_json()["messages"] == []


def _say_with_help(client, session_id, asked):
    return client.post(f"/api/sessions/{session_id}/turns", json={"text": "注文お願いします。", "asked": asked})


def test_help_is_stored(client, session_id):
    [said, _] = _say_with_help(client, session_id, ASKED).get_json()["messages"]
    assert said["help"] == {"asked": ASKED}
    ideas = {**ASKED, "kind": "ideas", "wish": "", "chosen": None}
    assert _say_with_help(client, session_id, ideas).get_json()["messages"][2]["help"] == {"asked": ideas}


@pytest.mark.parametrize(
    "asked",
    [
        "text",
        {},
        {**ASKED, "kind": "other"},
        {**ASKED, "kind": "ideas"},
        {**ASKED, "wish": " "},
        {**ASKED, "wish": "a" * (MAX_TURN_LENGTH + 1)},
        {**ASKED, "suggestions": []},
        {**ASKED, "suggestions": [1]},
        {**ASKED, "suggestions": ["はい。"] * (AMOUNT + 1)},
        {**ASKED, "suggestions": ["あ" * (MAX_SENTENCE_LENGTH + 1)], "chosen": 0},
        {**ASKED, "chosen": len(ASKED["suggestions"])},
        {**ASKED, "chosen": -1},
        {**ASKED, "chosen": True},
    ],
)
def test_invalid_help(client, session_id, llm, asked):
    assert _say_with_help(client, session_id, asked).status_code == 400
    assert llm.calls == []


def test_only_conversations_take_turns(client):
    kanji = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]["id"]
    assert _say(client, kanji).status_code == 404
    assert _say(client, 999).status_code == 404


def test_conversations_take_no_questions(client, session_id, llm):
    assert client.post(f"/api/sessions/{session_id}/messages", data={"content": "?"}).status_code == 404
    assert not llm.calls


def test_answer_for_a_deleted_conversation_is_dropped(app, client, session_id, llm):
    new_ids = []

    def respond():
        other = app.test_client()
        other.delete(f"/api/sessions/{session_id}")
        new_ids.append(other.post("/api/sessions", json={"kind": "conversation"}).get_json()["session"]["id"])
        return conversation_turn()

    llm.responses[ConversationTurn] = respond
    response = _say(client, session_id)
    assert (response.status_code, response.get_json()) == (404, {"error": str(SESSION_NOT_FOUND)})
    assert client.get(f"/api/sessions/{new_ids[0]}").get_json()["messages"] == []


def _wrap_up(client, session_id):
    return client.post(f"/api/sessions/{session_id}/summary")


def _resume(client, session_id):
    return client.delete(f"/api/sessions/{session_id}/summary")


def _get(client, session_id):
    return client.get(f"/api/sessions/{session_id}").get_json()


@pytest.fixture
def talked(client, session_id) -> int:
    """A conversation in which the learner said something that contains the quote of the summary."""
    assert _say(client, session_id, "友達と駅に会う。").get_json()["summary"] is None
    return session_id


def test_conversation_is_wrapped_up_and_resumed(client, talked, llm):
    before = _get(client, talked)
    closed = _wrap_up(client, talked).get_json()
    assert closed["summary"] == {**SUMMARY_RESULT, "misheard": []}
    assert closed["messages"] == before["messages"]
    assert _get(client, talked) == closed
    opened = _resume(client, talked).get_json()
    assert opened["summary"] is None
    assert opened["messages"] == before["messages"]
    assert len(_say(client, talked).get_json()["messages"]) == 4
    assert _wrap_up(client, talked).get_json()["summary"] == closed["summary"]
    assert llm.kinds().count("parse:ConversationSummary") == 2


def test_wrapping_up_and_resuming_twice_change_nothing(client, talked, llm):
    assert _wrap_up(client, talked).get_json() == _wrap_up(client, talked).get_json()
    assert llm.kinds().count("parse:ConversationSummary") == 1
    assert _resume(client, talked).get_json() == _resume(client, talked).get_json()


def test_closed_conversation_takes_no_turns(client, talked, llm):
    closed = _wrap_up(client, talked).get_json()
    calls = len(llm.calls)
    for text in ("はい。", "Hello"):
        response = _say(client, talked, text)
        assert (response.status_code, response.get_json()["error"]) == (409, str(Text("conversation.closed")))
    assert len(llm.calls) == calls
    assert _get(client, talked) == closed


def test_nothing_to_wrap_up(client, session_id, llm):
    _say(client, session_id, "Hello")
    response = _wrap_up(client, session_id)
    assert response.status_code == 422
    assert response.get_json()["error"] == str(Text("conversation.nothing_to_summarize"))
    assert llm.calls == []


def test_failed_summary_keeps_the_conversation_open(client, talked, llm):
    llm.fail.add("ConversationSummary")
    response = _wrap_up(client, talked)
    assert (response.status_code, response.get_json()["error"]) == (502, UNAVAILABLE)
    assert _get(client, talked)["summary"] is None


def test_turn_during_the_summary(app, client, talked, llm):
    def respond():
        assert _say(app.test_client(), talked).status_code == 200
        return conversation_summary()

    llm.responses[ConversationSummary] = respond
    response = _wrap_up(client, talked)
    assert (response.status_code, response.get_json()["error"]) == (409, str(Text("conversation.changed")))
    data = _get(client, talked)
    assert (len(data["messages"]), data["summary"]) == (4, None)


def test_summary_during_a_turn(app, client, talked, llm):
    def respond():
        assert _wrap_up(app.test_client(), talked).status_code == 200
        return conversation_turn()

    llm.responses[ConversationTurn] = respond
    response = _say(client, talked)
    assert (response.status_code, response.get_json()["error"]) == (409, str(Text("conversation.closed")))
    data = _get(client, talked)
    assert (len(data["messages"]), data["summary"]) == (2, {**SUMMARY_RESULT, "misheard": []})


def test_only_conversations_are_wrapped_up(client):
    kanji = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]["id"]
    for session_id in (kanji, 999):
        assert _wrap_up(client, session_id).status_code == 404
        assert _resume(client, session_id).status_code == 404


def test_messages_of_both_sides_are_spoken(client, session_id, synthesizer):
    user, assistant = _say(client, session_id).get_json()["messages"]
    response = _speech(client, session_id, assistant["id"])
    assert (response.status_code, response.mimetype) == (200, "audio/mpeg")
    assert response.data == silence(synthesizer.seconds)
    _speech(client, session_id, user["id"], KEITA)
    assert synthesizer.calls == [(PARTNER_REPLY, NANAMI), ("注文お願いします。", KEITA)]


def test_known_audio_is_not_synthesized_again(client, session_id, synthesizer):
    message_id = _say(client, session_id).get_json()["messages"][-1]["id"]
    etag = _speech(client, session_id, message_id).headers["ETag"]
    again = _speech(client, session_id, message_id, **{"If-None-Match": etag})
    assert (again.status_code, again.data, len(synthesizer.calls)) == (304, b"", 1)
    assert again.headers["Cache-Control"] == "private, no-cache"
    assert _speech(client, session_id, message_id, KEITA, **{"If-None-Match": etag}).status_code == 200


def test_speech_errors(client, session_id, synthesizer):
    message_id = _say(client, session_id).get_json()["messages"][-1]["id"]
    kanji = client.post("/api/sessions", json={"kind": "kanji"}).get_json()["session"]["id"]
    assert _speech(client, session_id, message_id, "en-US-AriaNeural").status_code == 400
    assert _speech(client, session_id, message_id, "").status_code == 400
    assert _speech(client, session_id, 999).status_code == 404
    assert _speech(client, kanji, message_id).status_code == 404
    assert synthesizer.calls == []
    synthesizer.fail = True
    response = _speech(client, session_id, message_id)
    assert response.status_code == 502
    assert response.get_json()["error"] == str(Text("voice.unavailable"))
    assert "ETag" not in response.headers


def test_voice_samples(client, synthesizer):
    assert client.get(f"/api/voices/{KEITA}/sample").mimetype == "audio/mpeg"
    assert client.get("/api/voices/other/sample").status_code == 400
    assert synthesizer.calls == [(SAMPLE_TEXT, KEITA)]


def test_page_offers_the_voices(client):
    page = client.get("/").get_data(as_text=True)
    for voice in VOICES:
        assert page.count(f'value="{voice.id}"') == 2  # start page and conversation


def _transcribe(client, data=WEBM):
    form = {"audio": (io.BytesIO(data), "recording")}
    return client.post("/api/transcriptions", data=form, content_type="multipart/form-data")


def test_recording_is_transcribed(client, transcriber):
    response = _transcribe(client)
    assert (response.status_code, response.get_json()) == (200, {"text": SPOKEN_TEXT})
    assert [(recording.data, recording.mime) for recording in transcriber.calls] == [(WEBM, "audio/webm")]


def test_silence_is_an_error(client, transcriber):
    transcriber.text = ""
    response = _transcribe(client)
    assert (response.status_code, response.get_json()) == (422, {"error": str(NO_SPEECH)})


def test_invalid_recordings(client, settings, transcriber):
    assert client.post("/api/transcriptions").status_code == 400
    assert _transcribe(client, b"").status_code == 400
    assert _transcribe(client, b"RIFF").get_json() == {"error": str(Text("recording.unsupported"))}
    response = _transcribe(client, WEBM + bytes(settings.max_recording_bytes))
    assert "larger than" in response.get_json()["error"]
    assert transcriber.calls == []


def test_failed_transcription(client, transcriber):
    transcriber.fail = True
    response = _transcribe(client)
    assert response.status_code == 502
    assert response.get_json()["error"] == UNAVAILABLE


def test_speed_follows_the_level(client, synthesizer, monkeypatch):
    first = client.get(f"/api/voices/{KEITA}/sample")
    slower = replace(PROFILES[DEFAULT_LEVEL], speaking_rate=-7)
    monkeypatch.setattr(config, "PROFILES", {**PROFILES, DEFAULT_LEVEL: slower})
    second = client.get(f"/api/voices/{KEITA}/sample", headers={"If-None-Match": first.headers["ETag"]})
    assert second.status_code == 200
    assert synthesizer.rates[-1] == -7


def test_correction_of_the_summary_is_marked_as_wrong(client, conn):
    session_id = client.post("/api/sessions", json={"kind": "conversation"}).get_json()["session"]["id"]
    address = f"/api/sessions/{session_id}/summary"
    assert client.put(f"{address}/corrections/0", json={"is_rejected": True}).status_code == 404
    client.post(f"/api/sessions/{session_id}/turns", json={"text": "友達と駅に会う。"})
    summary = client.post(address).get_json()["summary"]
    marked = client.put(f"{address}/corrections/0", json={"is_rejected": True}).get_json()["summary"]
    assert marked["corrections"] == [{**summary["corrections"][0], "is_rejected": True}]
    assert [facts["mistakes"] for facts in recent_facts(conn, "2000-01-01 00:00:00", [Kind.CONVERSATION])] == [[]]
    assert client.put(f"{address}/corrections/1", json={"is_rejected": True}).status_code == 404
    assert client.put(f"{address}/corrections/0", json={"is_rejected": False}).get_json()["summary"] == summary


def test_misheard_message(client, conn, llm):
    session_id = client.post("/api/sessions", json={"kind": "conversation"}).get_json()["session"]["id"]
    for text in ("友達と駅に会う。", "注文お願いします。"):
        data = client.post(f"/api/sessions/{session_id}/turns", json={"text": text}).get_json()
    own, answer = data["messages"][:2]
    assert not own["is_misheard"]
    address = f"/api/sessions/{session_id}/messages"
    marked = client.put(f"{address}/{own['id']}", json={"is_misheard": True}).get_json()
    assert [message["is_misheard"] for message in marked["messages"]] == [True, False, False, False]
    [facts] = recent_facts(conn, "2000-01-01 00:00:00", [Kind.CONVERSATION])
    assert facts["texts"] == ["注文お願いします。"]
    client.post(f"/api/sessions/{session_id}/summary")
    assert "友達と駅に会う。" not in llm.calls[-1][1][1]["content"]
    assert client.put(f"{address}/{answer['id']}", json={"is_misheard": True}).status_code == 404
    assert client.put(f"{address}/{own['id']}", json={"is_misheard": "yes"}).status_code == 400
    assert client.put(f"{address}/{own['id']}", json={"is_misheard": False}).get_json()["messages"] == data["messages"]


def test_misheard_message_after_the_summary(client, conn):
    session_id = client.post("/api/sessions", json={"kind": "conversation"}).get_json()["session"]["id"]
    for text in ("友達と駅に会う。", "注文お願いします。"):
        data = client.post(f"/api/sessions/{session_id}/turns", json={"text": text}).get_json()
    wrong, _, other, _ = data["messages"]
    assert client.post(f"/api/sessions/{session_id}/summary").get_json()["summary"]["misheard"] == []
    address = f"/api/sessions/{session_id}/messages"
    client.put(f"{address}/{other['id']}", json={"is_misheard": True})
    assert not has_only_rejected(conn, session_id)  # the summary does not contain it
    marked = client.put(f"{address}/{wrong['id']}", json={"is_misheard": True}).get_json()
    assert marked["summary"]["misheard"] == [0]
    assert has_only_rejected(conn, session_id)
    assert [facts["mistakes"] for facts in recent_facts(conn, "2000-01-01 00:00:00", [Kind.CONVERSATION])] == [[]]
    assert client.put(f"{address}/{wrong['id']}", json={"is_misheard": False}).get_json()["summary"]["misheard"] == []
