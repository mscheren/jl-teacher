"""GeminiClient against a mocked HTTP transport (no network)."""

import json
from collections.abc import Callable

import httpx2
import pytest

from jl_teacher.llm import transport as transport_module
from jl_teacher.llm.client import GeminiClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.kanji import KanjiRecognition, SessionTitle
from jl_teacher.llm.transport import MAX_RETRIES

MESSAGES = [{"role": "user", "content": "Hi"}]
SSE = {"content-type": "text/event-stream"}


class Api:
    """Scripted API: answers with `responses` in order (the last one repeats) and records the requests."""

    def __init__(self) -> None:
        self.responses: list[Callable[[], httpx2.Response]] = []
        self.requests: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.responses[min(len(self.requests), len(self.responses)) - 1]()

    def body(self, index: int = -1) -> dict:
        return json.loads(self.requests[index].content)


@pytest.fixture
def api() -> Api:
    return Api()


@pytest.fixture
def delays(monkeypatch) -> list[float]:
    """Record the waiting times instead of sleeping."""
    recorded: list[float] = []
    monkeypatch.setattr(transport_module.time, "sleep", recorded.append)
    return recorded


@pytest.fixture
def gemini(settings, api, delays) -> GeminiClient:
    return GeminiClient(settings, transport=httpx2.MockTransport(api.handle))


def _answer(content: str | None):
    return lambda: httpx2.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


def _status(code: int, headers: dict | None = None):
    return lambda: httpx2.Response(code, json={"error": {"message": "x"}}, headers=headers)


def _refused(code: int, message: str):
    """The OpenAI-compatible endpoint wraps its errors in a list."""
    return lambda: httpx2.Response(code, json=[{"error": {"code": code, "message": message}}])


def _connection_error():
    raise httpx2.ConnectError("refused")


def _events(*events: dict | str):
    lines = [event if isinstance(event, str) else json.dumps(event, ensure_ascii=False) for event in events]
    content = "".join(f"data: {line}\n\n" for line in lines).encode()
    return lambda: httpx2.Response(200, content=content, headers=SSE)


def _piece(text: str | None) -> dict:
    return {"choices": [{"delta": {"content": text}}]}


def test_parse_request_and_answer(gemini, api, settings):
    api.responses = [_answer('{"title": "T"}')]
    assert gemini.parse("model", MESSAGES, SessionTitle, "low") == SessionTitle(title="T")
    assert str(api.requests[0].url) == settings.gemini_base_url + "chat/completions"
    assert api.requests[0].headers["Authorization"] == "Bearer test-key"
    body = api.body()
    assert (body["model"], body["messages"], body["temperature"]) == ("model", MESSAGES, 0)
    assert body["reasoning_effort"] == "low"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "SessionTitle"


def test_temperature_can_be_raised(gemini, api):
    api.responses = [_answer('{"title": "T"}')]
    gemini.parse("model", MESSAGES, SessionTitle, None, temperature=0.4)
    assert api.body()["temperature"] == 0.4


def test_schema_is_strict_on_every_level(gemini, api):
    api.responses = [_answer(None)]
    with pytest.raises(LLMError):
        gemini.parse("model", MESSAGES, KanjiRecognition, None)
    json_schema = api.body()["response_format"]["json_schema"]
    assert json_schema["strict"] is True
    objects = [json_schema["schema"], *json_schema["schema"]["$defs"].values()]
    assert len(objects) == 4
    assert all(entry["additionalProperties"] is False for entry in objects)
    assert all(entry["required"] == list(entry["properties"]) for entry in objects)


def test_effort_is_omitted_when_not_set(gemini, api):
    api.responses = [_answer('{"title": "T"}')]
    gemini.parse("model", MESSAGES, SessionTitle, None)
    assert "reasoning_effort" not in api.body()


@pytest.mark.parametrize(
    "answer",
    [
        _answer(None),
        _answer('{"title": "cut o'),
        _answer('{"name": "T"}'),
        lambda: httpx2.Response(200, json={"choices": []}),
        lambda: httpx2.Response(200, text="<html>"),
    ],
)
def test_parse_without_usable_answer(gemini, api, answer):
    api.responses = [answer]
    with pytest.raises(LLMError, match="no usable answer"):
        gemini.parse("model", MESSAGES, SessionTitle, None)


@pytest.mark.parametrize(
    ("response", "message", "requests"),
    [
        (_status(429), "quota", MAX_RETRIES + 1),
        (_status(503), "unavailable", MAX_RETRIES + 1),
        (_connection_error, "request to the Gemini API failed", MAX_RETRIES + 1),
        (_status(400), "request to the Gemini API failed", 1),
        (_refused(400, "Please pass a valid API key"), "API key is not valid", 1),
        (_status(401), "API key is not valid", 1),
        (_status(403), "API key has no access", 1),
        (_refused(404, "models/x is not found for API version v1main"), 'model "model" is not available', 1),
    ],
)
def test_errors_are_mapped_and_retried_if_temporary(gemini, api, delays, response, message, requests):
    api.responses = [response]
    with pytest.raises(LLMError, match=message):
        gemini.parse("model", MESSAGES, SessionTitle, None)
    assert len(api.requests) == requests
    assert len(delays) == requests - 1


def test_retry_succeeds_with_growing_delays(gemini, api, delays):
    api.responses = [_status(503), _connection_error, _status(503), _answer('{"title": "T"}')]
    assert gemini.parse("model", MESSAGES, SessionTitle, None).title == "T"
    assert 0.375 <= delays[0] <= 0.5 < 0.75 <= delays[1] <= 1.0 < 1.5 <= delays[2] <= 2.0


@pytest.mark.parametrize(("header", "expected"), [("7", 7), ("9999", None), ("Wed, 21 Oct 2026 07:28:00 GMT", None)])
def test_retry_after_header(gemini, api, delays, header, expected):
    api.responses = [_status(429, {"retry-after": header}), _answer('{"title": "T"}')]
    gemini.parse("model", MESSAGES, SessionTitle, None)
    assert delays == [expected] if expected else delays[0] <= 0.5


def test_error_response_that_breaks_off(gemini, api):
    def broken():
        yield b"["
        raise httpx2.ReadError("connection lost")

    api.responses = [lambda: httpx2.Response(400, content=broken())]
    with pytest.raises(LLMError, match="request to the Gemini API failed"):
        list(gemini.stream("model", MESSAGES, None))


def test_errors_do_not_log_the_key(gemini, api, caplog):
    api.responses = [_status(401)]
    with pytest.raises(LLMError):
        gemini.parse("model", MESSAGES, SessionTitle, None)
    assert "HTTP 401" in caplog.text
    assert "test-key" not in caplog.text


def test_stream_yields_content_pieces(gemini, api):
    api.responses = [
        _events(_piece("Hel"), _piece(None), _piece("lo\u2028漢字"), {"choices": []}, "[DONE]", _piece("x"))
    ]
    assert list(gemini.stream("model", MESSAGES, "low")) == ["Hel", "lo\u2028漢字"]
    assert api.body() == {"model": "model", "messages": MESSAGES, "stream": True, "reasoning_effort": "low"}


def test_stream_retries_before_the_first_piece(gemini, api):
    api.responses = [_status(503), _events(_piece("ok"), "[DONE]")]
    assert list(gemini.stream("model", MESSAGES, None)) == ["ok"]


def test_stream_maps_api_errors(gemini, api):
    api.responses = [_status(503)]
    with pytest.raises(LLMError, match="unavailable"):
        list(gemini.stream("model", MESSAGES, None))


@pytest.mark.parametrize("broken", [{"error": {"code": 500, "message": "x"}}, "not json"])
def test_stream_error_after_first_piece(gemini, api, broken):
    api.responses = [_events(_piece("Hel"), broken)]
    pieces = gemini.stream("model", MESSAGES, None)
    assert next(pieces) == "Hel"
    with pytest.raises(LLMError, match="request to the Gemini API failed"):
        next(pieces)
    assert len(api.requests) == 1


def test_stream_rejects_other_content_type(gemini, api):
    api.responses = [_answer("Hi")]
    with pytest.raises(LLMError):
        list(gemini.stream("model", MESSAGES, None))
