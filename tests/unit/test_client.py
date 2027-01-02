"""OpenAICompatibleClient against a mocked HTTP transport (no network)."""

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx2
import pytest

from jl_teacher.catalogue import Text
from jl_teacher.config import Settings
from jl_teacher.llm import transport as transport_module
from jl_teacher.llm.client import CUT_OFF, REFUSED, OpenAICompatibleClient, llm_endpoint
from jl_teacher.llm.errors import LLMError, QuotaError
from jl_teacher.llm.schemas.kanji import KanjiRecognition, SessionTitle
from jl_teacher.llm.transport import CONNECT_RETRIES, MAX_RETRIES, STREAM_PAUSE_SECONDS, Endpoint, blocked
from tests.errors import raises

MESSAGES = [{"role": "user", "content": "Hi"}]
SSE = {"content-type": "text/event-stream"}
ENDPOINT = Endpoint("Example", "https://api.example.com/v1/", {"Authorization": "Bearer test-key"})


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
    """Record the waiting times instead of sleeping. The clock goes on as if the time had passed."""
    recorded: list[float] = []
    clock = time.monotonic
    monkeypatch.setattr(time, "sleep", recorded.append)
    monkeypatch.setattr(time, "monotonic", lambda: clock() + sum(recorded))
    return recorded


@pytest.fixture
def llm(api, delays) -> OpenAICompatibleClient:
    return OpenAICompatibleClient(ENDPOINT, transport=httpx2.MockTransport(api.handle))


def _answer(content: str | None):
    return lambda: httpx2.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


def _status(code: int, headers: dict | None = None):
    return lambda: httpx2.Response(code, json={"error": {"message": "x"}}, headers=headers)


def _refused(code: int, message: str):
    """The OpenAI-compatible endpoint wraps its errors in a list."""
    return lambda: httpx2.Response(code, json=[{"error": {"code": code, "message": message}}])


def _refused_with(error_code: str, status: int):
    return lambda: httpx2.Response(status, json={"error": {"message": "x", "code": error_code}})


def _connection_error():
    raise httpx2.ConnectError("refused")


def _connection_timeout():
    raise httpx2.ConnectTimeout("no packets")


def _lost_connection():
    raise httpx2.ReadError("lost")


def _events(*events: dict | str):
    lines = [event if isinstance(event, str) else json.dumps(event, ensure_ascii=False) for event in events]
    content = "".join(f"data: {line}\n\n" for line in lines).encode()
    return lambda: httpx2.Response(200, content=content, headers=SSE)


def _piece(text: str | None) -> dict:
    return {"choices": [{"delta": {"content": text}}]}


def test_parse_request_and_answer(llm, api):
    api.responses = [_answer('{"title": "T"}')]
    assert llm.parse("model", MESSAGES, SessionTitle, "low") == SessionTitle(title="T")
    assert str(api.requests[0].url) == "https://api.example.com/v1/chat/completions"
    assert api.requests[0].headers["Authorization"] == "Bearer test-key"
    body = api.body()
    assert (body["model"], body["messages"], body["temperature"]) == ("model", MESSAGES, 0)
    assert body["reasoning_effort"] == "low"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "SessionTitle"


def test_temperature_can_be_raised(llm, api):
    api.responses = [_answer('{"title": "T"}')]
    llm.parse("model", MESSAGES, SessionTitle, None, temperature=0.4)
    assert api.body()["temperature"] == 0.4


def test_schema_is_strict_on_every_level(llm, api):
    api.responses = [_answer(None)]
    with pytest.raises(LLMError):
        llm.parse("model", MESSAGES, KanjiRecognition, None)
    json_schema = api.body()["response_format"]["json_schema"]
    assert json_schema["strict"] is True
    objects = [json_schema["schema"], *json_schema["schema"]["$defs"].values()]
    assert len(objects) == 4
    assert all(entry["additionalProperties"] is False for entry in objects)
    assert all(entry["required"] == list(entry["properties"]) for entry in objects)


def test_effort_is_omitted_when_not_set(llm, api):
    api.responses = [_answer('{"title": "T"}')]
    llm.parse("model", MESSAGES, SessionTitle, None)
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
def test_parse_without_usable_answer(llm, api, answer):
    api.responses = [answer]
    with raises(LLMError, "model.not_usable"):
        llm.parse("model", MESSAGES, SessionTitle, None)


@pytest.mark.parametrize(
    ("response", "text", "requests"),
    [
        (_status(429), Text("model.no_quota", provider="Example"), MAX_RETRIES + 1),
        (_refused_with("insufficient_quota", 429), Text("model.no_credit", provider="Example"), 1),
        (_refused_with("content_filter", 400), blocked("Example"), 1),
        (_refused_with("content_policy_violation", 400), blocked("Example"), 1),
        (_status(503), Text("model.unavailable", provider="Example"), MAX_RETRIES + 1),
        (_connection_error, Text("model.not_reachable", provider="Example"), CONNECT_RETRIES + 1),
        (_connection_timeout, Text("model.not_reachable", provider="Example"), CONNECT_RETRIES + 1),
        (_lost_connection, Text("model.failed", provider="Example"), MAX_RETRIES + 1),
        (_status(400), Text("model.failed", provider="Example"), 1),
        (_refused(400, "Please pass a valid API key"), Text("model.invalid_key", provider="Example"), 1),
        (_refused(400, "Invalid Auth key."), Text("model.invalid_key", provider="Example"), 1),
        (_status(401), Text("model.invalid_key", provider="Example"), 1),
        (_status(403), Text("model.no_access", provider="Example"), 1),
        (
            _refused(404, "models/x is not found for API version v1main"),
            Text("model.unknown", provider="Example", model="model"),
            1,
        ),
    ],
)
def test_errors_are_mapped_and_retried_if_temporary(llm, api, delays, response, text, requests):
    api.responses = [response]
    with pytest.raises(LLMError) as error:
        llm.parse("model", MESSAGES, SessionTitle, None)
    assert error.value.text == text
    assert len(api.requests) == requests
    assert len(delays) == requests - 1


@pytest.mark.parametrize("response", [_status(429), _refused_with("insufficient_quota", 429)])
def test_exhausted_quota_has_its_own_error(llm, api, response):
    api.responses = [response]
    with pytest.raises(QuotaError):
        llm.parse("model", MESSAGES, SessionTitle, None)


UNFINISHED = [
    ({"finish_reason": "length"}, CUT_OFF),
    ({"finish_reason": "content_filter"}, blocked("Example")),
    ({"finish_reason": "stop", "refusal": "I cannot help with that."}, REFUSED),
]


def _choice(kind: str, content: str, finish_reason: str, refusal: str | None = None) -> dict:
    return {"choices": [{kind: {"content": content, "refusal": refusal}, "finish_reason": finish_reason}]}


@pytest.mark.parametrize(("values", "text"), UNFINISHED)
def test_unfinished_answer(llm, api, values, text):
    api.responses = [lambda: httpx2.Response(200, json=_choice("message", '{"title": "T"}', **values))]
    with pytest.raises(LLMError) as error:
        llm.parse("model", MESSAGES, SessionTitle, None)
    assert error.value.text == text
    assert len(api.requests) == 1


@pytest.mark.parametrize(("values", "text"), UNFINISHED)
def test_unfinished_stream(llm, api, values, text):
    api.responses = [_events(_piece("Hel"), _choice("delta", "lo", **values), "[DONE]")]
    pieces = []
    with pytest.raises(LLMError) as error:
        pieces.extend(llm.stream("model", MESSAGES, None))
    assert error.value.text == text


def test_finished_stream(llm, api):
    api.responses = [_events(_piece("Hel"), _choice("delta", "lo", "stop"), "[DONE]")]
    assert list(llm.stream("model", MESSAGES, None)) == ["Hel", "lo"]


def test_nothing_is_sent_without_a_key(api):
    client = OpenAICompatibleClient(Endpoint("Example", "https://a.b/", None), httpx2.MockTransport(api.handle))
    with raises(LLMError, "model.no_key"):
        client.parse("model", MESSAGES, SessionTitle, None)
    assert not api.requests


def test_endpoint_from_the_settings():
    endpoint = llm_endpoint(Settings(llm_api_key="secret"))
    assert (endpoint.label, endpoint.headers) == ("Google Gemini", {"Authorization": "Bearer secret"})
    assert endpoint.base_url == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert "secret" not in repr(endpoint)


def test_retry_succeeds_with_growing_delays(llm, api, delays):
    api.responses = [_status(503), _connection_error, _status(503), _answer('{"title": "T"}')]
    assert llm.parse("model", MESSAGES, SessionTitle, None).title == "T"
    assert 0.375 <= delays[0] <= 0.5 < 0.75 <= delays[1] <= 1.0 < 1.5 <= delays[2] <= 2.0


@pytest.mark.parametrize(("header", "expected"), [("7", 7), ("59", 59), ("Wed, 21 Oct 2026 07:28:00 GMT", None)])
def test_retry_after_header(llm, api, delays, header, expected):
    api.responses = [_status(429, {"retry-after": header}), _answer('{"title": "T"}')]
    llm.parse("model", MESSAGES, SessionTitle, None)
    assert delays == [expected] if expected else delays[0] <= 0.5


@pytest.mark.parametrize("waits", [["60"], ["40", "20"]], ids=["one wait", "all waits together"])
def test_wait_beyond_the_time_limit_fails_at_once(llm, api, delays, waits):
    api.responses = [_status(429, {"retry-after": seconds}) for seconds in waits]
    with raises(LLMError, "model.no_quota"):
        llm.parse("model", MESSAGES, SessionTitle, None)
    assert delays == [float(seconds) for seconds in waits[:-1]]


def test_attempts_share_the_time_limit(llm, api):
    api.responses = [_status(503, {"retry-after": "20"}), _status(503, {"retry-after": "35"}), _events("[DONE]")]
    list(llm.stream("model", MESSAGES, None))
    first, second, third = (request.extensions["timeout"] for request in api.requests)
    assert (first["connect"], first["read"]) == (10, pytest.approx(60, abs=1))
    assert (second["connect"], second["read"]) == (10, pytest.approx(40, abs=1))
    assert third["connect"] == pytest.approx(5, abs=1)
    assert third["read"] == STREAM_PAUSE_SECONDS  # a pause in the answer may last longer than the rest of the limit


def test_error_response_that_breaks_off(llm, api):
    def broken():
        yield b"["
        raise httpx2.ReadError("connection lost")

    api.responses = [lambda: httpx2.Response(400, content=broken())]
    with raises(LLMError, "model.failed"):
        list(llm.stream("model", MESSAGES, None))


def test_errors_do_not_log_the_key(llm, api, caplog):
    api.responses = [_status(401)]
    with pytest.raises(LLMError):
        llm.parse("model", MESSAGES, SessionTitle, None)
    assert "HTTP 401" in caplog.text
    assert "test-key" not in caplog.text


def test_stream_yields_content_pieces(llm, api):
    api.responses = [
        _events(_piece("Hel"), _piece(None), _piece("lo\u2028漢字"), {"choices": []}, "[DONE]", _piece("x"))
    ]
    assert list(llm.stream("model", MESSAGES, "low")) == ["Hel", "lo\u2028漢字"]
    assert api.body() == {"model": "model", "messages": MESSAGES, "stream": True, "reasoning_effort": "low"}


def test_stream_retries_before_the_first_piece(llm, api):
    api.responses = [_status(503), _events(_piece("ok"), "[DONE]")]
    assert list(llm.stream("model", MESSAGES, None)) == ["ok"]


def test_stream_maps_api_errors(llm, api):
    api.responses = [_status(503)]
    with raises(LLMError, "model.unavailable"):
        list(llm.stream("model", MESSAGES, None))


@pytest.mark.parametrize("broken", [{"error": {"code": 500, "message": "x"}}, "not json"])
def test_stream_error_after_first_piece(llm, api, broken):
    api.responses = [_events(_piece("Hel"), broken)]
    pieces = llm.stream("model", MESSAGES, None)
    assert next(pieces) == "Hel"
    with raises(LLMError, "model.failed"):
        next(pieces)
    assert len(api.requests) == 1


def test_stream_rejects_other_content_type(llm, api):
    api.responses = [_answer("Hi")]
    with pytest.raises(LLMError):
        list(llm.stream("model", MESSAGES, None))


@pytest.fixture
def silent_server(monkeypatch):
    """A client with short time limits. The server sends `chunks` and then nothing more. Returns the requests, too."""
    release = threading.Event()
    requests: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        chunks: tuple[bytes, ...] = ()

        def do_POST(self):  # pylint: disable=invalid-name
            requests.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            for chunk in Handler.chunks:
                self.wfile.write(chunk)
            release.wait(10)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(transport_module, "STREAM_PAUSE_SECONDS", 1.7)

    def client(*chunks: bytes) -> tuple[OpenAICompatibleClient, list[str]]:
        Handler.chunks = chunks
        address = f"http://127.0.0.1:{server.server_port}/"
        return OpenAICompatibleClient(Endpoint("Example", address, {}, time_limit=1.2)), requests

    yield client
    release.set()
    server.shutdown()
    server.server_close()


def test_no_answer_within_the_time_limit(silent_server):
    client, requests = silent_server()
    start = time.monotonic()
    with raises(LLMError, "model.no_answer", provider="Example"):
        client.parse("model", MESSAGES, SessionTitle, None)
    assert 1 <= time.monotonic() - start < 5
    assert len(requests) == 1


def test_stream_that_stops(silent_server):
    head = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n"
    client, requests = silent_server(head, f"data: {json.dumps(_piece('Hel'))}\n\n".encode())
    pieces = client.stream("model", MESSAGES, None)
    assert next(pieces) == "Hel"
    start = time.monotonic()
    with raises(LLMError, "model.no_answer", provider="Example"):
        next(pieces)
    assert 1.5 <= time.monotonic() - start < 3  # longer than the time limit
    assert len(requests) == 1
