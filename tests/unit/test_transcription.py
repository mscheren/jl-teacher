"""GeminiTranscriber against a mocked HTTP transport (no network). Retries are tested in test_client.py."""

import base64
import json

import httpx2
import pytest

from jl_teacher.audio import Recording
from jl_teacher.llm import transport as transport_module
from jl_teacher.llm.errors import LLMError
from jl_teacher.speech.transcription import GeminiTranscriber, normalize
from tests.fakes import WEBM

RECORDING = Recording(data=WEBM, mime="audio/webm")


@pytest.fixture
def transcribe(settings, monkeypatch):
    """Transcribe RECORDING with the given response of the API. Returns the text and the request."""
    monkeypatch.setattr(transport_module.time, "sleep", lambda _seconds: None)

    def run(response):
        requests = []

        def handle(request):
            requests.append(request)
            return response

        return GeminiTranscriber(settings, httpx2.MockTransport(handle)).transcribe(RECORDING), requests[-1]

    return run


def _interaction(*texts):
    steps = [{"type": "model_output", "content": [{"type": "text", "text": text}]} for text in texts]
    return httpx2.Response(200, json={"status": "completed", "steps": steps})


def test_request_and_answer(transcribe):
    text, request = transcribe(_interaction("ラーメンを 1 つと", "ビールをください。"))
    assert text == "ラーメンを1つとビールをください。"
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert request.headers["x-goog-api-key"] == "test-key"
    body = json.loads(request.content)
    assert (body["model"], body["store"]) == ("gemini-transcribe-1", False)
    audio = {"type": "audio", "data": base64.b64encode(WEBM).decode(), "mime_type": "audio/webm"}
    assert body["input"] == [audio]
    assert body["generation_config"] == {"transcription_config": {"mode": {"type": "verbatim"}}}


@pytest.mark.parametrize(
    "response", [_interaction(), _interaction(""), httpx2.Response(200, json={"status": "completed"})]
)
def test_silence_is_an_empty_text(transcribe, response):
    assert transcribe(response)[0] == ""


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx2.Response(200, text="<html>"), "could not be recognized"),
        (httpx2.Response(200, json={"status": "failed"}), "could not be recognized"),
        (httpx2.Response(429, json={}), "quota"),
        (httpx2.Response(400, json={}), "failed"),
        (httpx2.Response(401, json={}), "API key is not valid"),
        (httpx2.Response(404, json={}), 'model "gemini-transcribe-1" is not available'),
    ],
)
def test_errors(transcribe, response, message):
    with pytest.raises(LLMError, match=message):
        transcribe(response)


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
