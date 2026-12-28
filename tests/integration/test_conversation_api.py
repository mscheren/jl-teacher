"""Conversation and speech through the Flask API with the fake clients."""

import io

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.services.conversation import NOT_UNDERSTOOD
from jl_teacher.speech.synthesis import VOICES
from jl_teacher.web.conversation import MAX_TURN_LENGTH
from jl_teacher.web.responses import SESSION_NOT_FOUND
from jl_teacher.web.speech import NO_SPEECH, SAMPLE_TEXT
from tests.fakes import PARTNER_REPLY, SPOKEN_TEXT, UNAVAILABLE, WEBM, conversation_turn, silence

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
