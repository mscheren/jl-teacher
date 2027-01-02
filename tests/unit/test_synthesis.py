"""EdgeSynthesizer with a replaced edge-tts client (no network)."""

import asyncio
from unittest.mock import Mock

import aiohttp
import pytest
from edge_tts.exceptions import NoAudioReceived

from jl_teacher.speech import synthesis
from jl_teacher.speech.synthesis import VOICES, EdgeSynthesizer, SpeechError
from tests.errors import raises

VOICE = VOICES[0].id


@pytest.fixture
def edge(monkeypatch):
    """Replace the client. The returned function sets what its stream does."""

    def replace(stream):
        requests = []

        class Client:
            def __init__(self, text, voice, *, rate):
                requests.append((text, voice, rate))

            def stream(self):
                return stream()

        monkeypatch.setattr(synthesis, "Communicate", Client)
        return requests

    return replace


def test_audio_chunks_are_joined(edge):
    async def stream():
        yield {"type": "audio", "data": b"ab"}
        yield {"type": "SentenceBoundary", "offset": 0.0, "duration": 1.0, "text": "はい。"}
        yield {"type": "audio", "data": b"c"}

    requests = edge(stream)
    assert EdgeSynthesizer().synthesize("はい。", VOICE) == b"abc"
    EdgeSynthesizer().synthesize("はい。", VOICE, -5)
    assert requests == [("はい。", VOICE, "+0%"), ("はい。", VOICE, "-5%")]


NO_NETWORK = aiohttp.ClientConnectorError(Mock(ssl=None), OSError("dns"))


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (NoAudioReceived("none"), "voice.unavailable"),
        (aiohttp.ClientConnectionError("lost"), "voice.unavailable"),
        (OSError("x"), "voice.unavailable"),
        (NO_NETWORK, "voice.not_reachable"),
    ],
)
def test_failures_are_speech_errors(edge, error, text):
    async def stream():
        raise error
        yield

    edge(stream)
    with raises(SpeechError, text):
        EdgeSynthesizer().synthesize("はい。", VOICE)


def test_service_that_does_not_answer_is_a_speech_error(edge, monkeypatch):
    async def stream():
        await asyncio.sleep(5)
        yield {"type": "audio", "data": b"late"}

    edge(stream)
    monkeypatch.setattr(synthesis, "TIMEOUT_SECONDS", 0.01)
    with pytest.raises(SpeechError):
        EdgeSynthesizer().synthesize("はい。", VOICE)
