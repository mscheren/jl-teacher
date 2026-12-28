"""The transcribers against a mocked HTTP transport (no network). Retries are tested in test_client.py."""

import base64
import json
import time
from dataclasses import replace

import httpx2
import pytest

from jl_teacher.audio import Recording
from jl_teacher.llm.errors import LLMError
from jl_teacher.speech.services import SPEECH_SERVICES
from jl_teacher.speech.transcription import (
    GeminiTranscriber,
    OpenAITranscriber,
    create_transcriber,
    normalize,
)
from tests.errors import raises
from tests.fakes import WEBM

RECORDING = Recording(data=WEBM, mime="audio/webm")


@pytest.fixture
def transcribe(settings, monkeypatch):
    """Transcribe RECORDING with the given response of the API. Returns the text and the request."""
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    gemini = replace(settings, speech_base_url="https://gemini.example.com/v1/", model_transcription="gemini-model")

    def run(response, used=gemini):
        requests = []

        def handle(request):
            requests.append(request)
            return response

        create = OpenAITranscriber if used.speech_service == "openai" else GeminiTranscriber
        return create(used, httpx2.MockTransport(handle)).transcribe(RECORDING), requests[-1]

    return run


def _interaction(*texts):
    steps = [{"type": "model_output", "content": [{"type": "text", "text": text}]} for text in texts]
    return httpx2.Response(200, json={"status": "completed", "steps": steps})


def test_request_and_answer(transcribe):
    text, request = transcribe(_interaction("ラーメンを 1 つと", "ビールをください。"))
    assert text == "ラーメンを1つとビールをください。"
    assert str(request.url) == "https://gemini.example.com/v1/interactions"
    assert request.headers["x-goog-api-key"] == "test-key"
    body = json.loads(request.content)
    assert (body["model"], body["store"]) == ("gemini-model", False)
    audio = {"type": "audio", "data": base64.b64encode(WEBM).decode(), "mime_type": "audio/webm"}
    assert body["input"] == [audio]
    assert body["generation_config"] == {"transcription_config": {"mode": {"type": "verbatim"}}}


@pytest.mark.parametrize(
    "response", [_interaction(), _interaction(""), httpx2.Response(200, json={"status": "completed"})]
)
def test_silence_is_an_empty_text(transcribe, response):
    assert transcribe(response)[0] == ""


@pytest.mark.parametrize(
    ("response", "key", "values"),
    [
        (httpx2.Response(200, text="<html>"), "recording.not_recognized", {}),
        (httpx2.Response(200, json={"status": "failed"}), "recording.not_recognized", {}),
        (httpx2.Response(429, json={}), "model.no_quota", {}),
        (httpx2.Response(400, json={}), "model.failed", {}),
        (httpx2.Response(401, json={}), "model.invalid_key", {"provider": "gemini.example.com"}),
        (httpx2.Response(404, json={}), "model.unknown", {"provider": "gemini.example.com", "model": "gemini-model"}),
    ],
)
def test_errors(transcribe, response, key, values):
    with raises(LLMError, key, **values):
        transcribe(response)


@pytest.fixture
def openai(settings):
    return replace(
        settings,
        speech_service="openai",
        speech_api_key="openai-key",
        speech_base_url=SPEECH_SERVICES["openai"].base_url,  # a known provider needs a key
        model_transcription="openai-model",
    )


def test_openai_request_and_answer(transcribe, openai):
    text, request = transcribe(httpx2.Response(200, json={"text": " いくらですか? ", "usage": {}}), openai)
    assert text == "いくらですか？"
    assert str(request.url) == f"{openai.speech_base_url}audio/transcriptions"
    assert request.headers["Authorization"] == "Bearer openai-key"
    assert request.headers["Content-Type"].startswith("multipart/form-data; boundary=")
    body = request.content
    assert b'name="model"\r\n\r\nopenai-model\r\n' in body
    assert b'name="file"; filename="recording.webm"\r\nContent-Type: audio/webm\r\n\r\n' + WEBM in body


def test_openai_silence_is_an_empty_text(transcribe, openai):
    assert transcribe(httpx2.Response(200, json={"text": ""}), openai)[0] == ""


@pytest.mark.parametrize(
    ("response", "key", "values"),
    [
        (httpx2.Response(200, text="<html>"), "recording.not_recognized", {}),
        (httpx2.Response(200, json={"text": None}), "recording.not_recognized", {}),
        (httpx2.Response(401, json={}), "model.invalid_key", {"provider": "OpenAI"}),
        (httpx2.Response(404, json={}), "model.unknown", {"provider": "OpenAI", "model": "openai-model"}),
    ],
)
def test_openai_errors(transcribe, openai, response, key, values):
    with raises(LLMError, key, **values):
        transcribe(response, openai)


def test_missing_openai_key_sends_nothing(transcribe, openai):
    with raises(LLMError, "model.no_key"):
        transcribe(httpx2.Response(200, json={"text": "x"}), replace(openai, speech_api_key=""))


def test_client_fits_the_service(settings, openai):
    assert isinstance(create_transcriber(settings), GeminiTranscriber)
    assert isinstance(create_transcriber(openai), OpenAITranscriber)
    assert create_transcriber(replace(settings, speech_service="off")) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            " ラーメンを 1 つと、 ビールを 2 本ください。いくらですか? ",
            "ラーメンを1つと、ビールを2本ください。いくらですか？",
        ),
        ("この smart phone は高い!", "このsmart phoneは高い！"),
        ("Hello, how are you? ", "Hello, how are you?"),
        ("  ", ""),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected
