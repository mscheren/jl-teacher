"""The connection test with a simulated provider, a small HTTP server on this computer."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from jl_teacher.config import Settings, default_models
from jl_teacher.llm.capabilities import Capabilities, CapabilityMemory
from jl_teacher.llm.client import OpenAICompatibleClient, llm_endpoint
from jl_teacher.services.connection_test import IMAGE_TEXT, ConnectionTest
from tests.fakes import UNAVAILABLE, FakeTranscriber, with_models

KEY = "secret-key"
FUNCTIONS = ("chat", "correction", "conversation", "focus", "recognition")


class Provider:
    """`reject(body)` returns the message of an error 400 or None, `answer(body)` the content of the answer."""

    def __init__(self):
        self.requests: list[dict] = []
        self.reject = lambda body: None
        self.answer = self.good_answer

    @staticmethod
    def has_image(body) -> bool:
        return isinstance(body["messages"][-1]["content"], list)

    def good_answer(self, body) -> str:
        if body.get("stream"):
            return "OK"
        return json.dumps({"answer": IMAGE_TEXT if self.has_image(body) else "Japanese"})


@pytest.fixture
def provider():
    return Provider()


@pytest.fixture
def base_url(provider):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            provider.requests.append(body)
            message = provider.reject(body)
            if message is not None:
                self._send(400, json.dumps({"error": {"message": message}}), "application/json")
            elif body.get("stream"):
                event = json.dumps({"choices": [{"delta": {"content": provider.answer(body)}}]})
                self._send(200, f"data: {event}\n\ndata: [DONE]\n\n", "text/event-stream")
            else:
                content = {"choices": [{"message": {"content": provider.answer(body)}}]}
                self._send(200, json.dumps(content), "application/json")

        def _send(self, status, text, content_type):
            self.send_response(status)
            self.send_header("content-type", content_type)
            self.send_header("content-length", str(len(text.encode())))
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1/"
    server.shutdown()
    server.server_close()


@pytest.fixture
def memory():
    return CapabilityMemory()


@pytest.fixture
def run(base_url, memory):
    def test(transcriber=None, **functions):
        settings = Settings(llm_api_key=KEY, llm_provider="other", llm_base_url=base_url, models=default_models("m"))
        settings = with_models(settings, **functions)
        client = OpenAICompatibleClient(llm_endpoint(settings), memory=memory)
        checks = ConnectionTest(client, transcriber, memory, settings).run()
        return {check["function"]: (check["status"], check["message"]) for check in checks}

    return test


OK = ("ok", "")


def test_everything_works(run, provider, memory, base_url):
    assert run() == dict.fromkeys(FUNCTIONS, OK)
    assert len(provider.requests) == 4  # the learning focus has another effort than the correction
    assert memory.get(base_url, "m") is None


def test_different_models_are_tested_separately(run, provider):
    assert set(run(conversation={"model": "other"}).values()) == {OK}
    assert [body["model"] for body in provider.requests] == ["m", "m", "other", "m", "m"]


def test_nothing_else_is_tested_if_the_first_check_fails(run, provider):
    provider.reject = lambda body: "This model is not enabled."
    checks = run(chat={"effort": None})
    assert list(checks) == ["chat"]
    assert checks["chat"][0] == "error"
    assert KEY not in checks["chat"][1]
    assert len(provider.requests) == 1


def test_empty_answer(run, provider):
    provider.answer = lambda body: ""
    assert run() == {"chat": ("error", "The model returned an empty answer.")}


@pytest.mark.parametrize("message", ["reasoning_effort is not supported", "Bad request"])
def test_rejected_effort_is_a_warning(run, provider, memory, base_url, message):
    provider.reject = lambda body: message if "reasoning_effort" in body else None
    checks = run()
    assert {status for status, _ in checks.values()} == {"warning"}
    assert checks["chat"][1] == 'The model rejects the reasoning effort "low". It is left out.'
    assert memory.get(base_url, "m").rejected_efforts == {"low", "medium"}


def test_rejected_temperature_is_no_problem(run, provider, memory, base_url):
    provider.reject = lambda body: "Bad request" if "temperature" in body else None
    assert run(correction={"effort": None}, conversation={"effort": None})["correction"] == OK
    assert memory.get(base_url, "m").temperature is False


def _formats(*rejected):
    return lambda body: "Bad request" if body.get("response_format", {}).get("type") in rejected else None


@pytest.mark.parametrize(
    ("rejected", "answer_format"), [(("json_schema",), "json_object"), (("json_schema", "json_object"), "prompt")]
)
def test_weaker_formats_are_a_warning(run, provider, memory, base_url, rejected, answer_format):
    provider.reject = _formats(*rejected)
    status, message = run()["correction"]
    assert (status, "does not guarantee the format" in message) == ("warning", True)
    assert memory.get(base_url, "m").answer_format == answer_format


def test_ignored_format_is_noticed(run, provider, memory, base_url):
    def answer(body):
        is_in_prompt = "JSON schema" in str(body["messages"][0]["content"])
        return provider.good_answer(body) if body.get("stream") or is_in_prompt else "It is Japanese."

    provider.answer = answer
    checks = run()
    assert (checks["correction"][0], checks["recognition"][0]) == ("warning", "warning")
    assert memory.get(base_url, "m").answer_format == "json_object"


def test_no_structured_answer_at_all(run, provider, memory, base_url):
    provider.answer = lambda body: "OK"
    checks = run()
    assert (checks["chat"], checks["correction"][0], checks["conversation"][0]) == (OK, "error", "error")
    assert memory.get(base_url, "m") == Capabilities()


def test_missing_image_input_is_a_warning(run, provider):
    provider.reject = lambda body: "Images are not supported" if provider.has_image(body) else None
    checks = run()
    assert (checks["correction"], checks["recognition"][0]) == (OK, "warning")


def test_ignored_image_is_noticed(run, provider):
    provider.answer = lambda body: "OK" if body.get("stream") else '{"answer": "I see no image"}'
    assert run()["recognition"] == ("warning", "The model did not read the Kanji in the test image.")


@pytest.mark.parametrize(
    ("transcriber", "expected"),
    [
        (FakeTranscriber(), OK),
        (FakeTranscriber(text=""), ("warning", "The service did not understand the test recording.")),
        (FakeTranscriber(fail=True), ("warning", UNAVAILABLE)),
    ],
)
def test_speech_is_tested_even_if_the_model_fails(run, provider, transcriber, expected):
    assert run(transcriber)["speech"] == expected
    provider.reject = lambda body: "This model is not enabled."
    assert run(transcriber, chat={"effort": None})["speech"] == expected
    assert transcriber.calls[0].mime == "audio/mpeg"


def test_test_starts_without_earlier_results(run, memory, base_url):
    memory.set(base_url, "m", Capabilities(formats=("prompt",), temperature=False))
    assert run()["correction"] == OK
    assert memory.get(base_url, "m") is None
