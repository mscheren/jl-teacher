"""Requests adapt to a simulated model that rejects optional parameters."""

import json
from dataclasses import replace

import httpx2
import pytest

from jl_teacher.llm import capabilities as capabilities_module
from jl_teacher.llm.capabilities import Capabilities, CapabilityMemory
from jl_teacher.llm.client import NOT_USABLE, OpenAICompatibleClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.llm.schemas.kanji import SessionTitle
from jl_teacher.llm.transport import Endpoint

ENDPOINT = Endpoint("Example", "https://example.com/v1/", {})
MESSAGES = [{"role": "system", "content": "Name it."}, {"role": "user", "content": "Hi"}]
ANSWER = '{"title": "T"}'


def _openai(message: str, param: str | None = None):
    return 400, {"error": {"message": message, "type": "invalid_request_error", "param": param, "code": None}}


def _gemini(message: str):
    return 400, [{"error": {"code": 400, "message": message, "status": "INVALID_ARGUMENT"}}]


def _mistral(name: str):
    return 422, {
        "detail": [{"type": "extra_forbidden", "loc": ["body", name], "msg": "Extra inputs are not permitted"}]
    }


TEMPERATURE = _openai("Unsupported value: 'temperature' does not support 0 with this model.", "temperature")
EFFORT = _openai("Unrecognized request argument supplied: reasoning_effort")
SCHEMA = _openai("Invalid parameter: 'response_format' of type 'json_schema' is not supported.", "response_format")
OBJECT = _openai("'json_object' is not supported by this model.")


class Model:
    """A simulated API. `rejections` are pairs of a condition for the request and the error."""

    def __init__(self, *rejections, answers=(ANSWER,)):
        self.rejections = rejections
        self.answers = list(answers)
        self.requests: list[dict] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        for is_rejected, (status, error) in self.rejections:
            if is_rejected(body):
                return httpx2.Response(status, json=error)
        content = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if body.get("stream"):
            event = json.dumps({"choices": [{"delta": {"content": content}}]})
            headers = {"content-type": "text/event-stream"}
            return httpx2.Response(200, text=f"data: {event}\n\ndata: [DONE]\n\n", headers=headers)
        return httpx2.Response(200, json={"choices": [{"message": {"content": content}}]})

    def client(self, endpoint=ENDPOINT, memory=None) -> OpenAICompatibleClient:
        return OpenAICompatibleClient(endpoint, httpx2.MockTransport(self.handle), memory)


def has(name):
    return lambda body: name in body


def has_format(name):
    return lambda body: body.get("response_format", {}).get("type") == name


NO_TEMPERATURE = (has("temperature"), TEMPERATURE)
NO_EFFORT = (has("reasoning_effort"), EFFORT)
NO_SCHEMA = (has_format("json_schema"), SCHEMA)
NO_OBJECT = (has_format("json_object"), OBJECT)


@pytest.mark.parametrize(
    ("rejection", "missing"),
    [
        (NO_TEMPERATURE, "temperature"),
        ((has("temperature"), _openai("temperature: must be 1 for this model")), "temperature"),
        ((has("temperature"), _mistral("temperature")), "temperature"),
        (NO_EFFORT, "reasoning_effort"),
        ((has("reasoning_effort"), _gemini("Thinking level is not supported for this model.")), "reasoning_effort"),
        ((has("reasoning_effort"), _mistral("reasoning_effort")), "reasoning_effort"),
    ],
)
def test_rejected_parameter_is_left_out_and_remembered(rejection, missing):
    model = Model(rejection)
    client = model.client()
    assert client.parse("m", MESSAGES, SessionTitle, "low").title == "T"
    first, second = model.requests
    assert second == {name: value for name, value in first.items() if name != missing}
    client.parse("m", MESSAGES, SessionTitle, "low")
    assert len(model.requests) == 3
    assert missing not in model.requests[2]


def test_all_parameters_are_adapted_in_one_request():
    model = Model(NO_TEMPERATURE, NO_EFFORT, NO_SCHEMA, NO_OBJECT)
    assert model.client().parse("m", MESSAGES, SessionTitle, "low").title == "T"
    assert len(model.requests) == 5
    assert model.requests[-1].keys() == {"model", "messages"}


def test_no_endless_repetition():
    model = Model((lambda _body: True, _openai("temperature reasoning_effort response_format")))
    with pytest.raises(LLMError, match="request to the Example API failed"):
        model.client().parse("m", MESSAGES, SessionTitle, "low")
    assert len(model.requests) == 5


@pytest.mark.parametrize("error", [_openai("The image is too large."), _openai("messages: at least one is required")])
def test_other_errors_are_not_repeated(error):
    model = Model((lambda _body: True, error))
    with pytest.raises(LLMError):
        model.client().parse("m", MESSAGES, SessionTitle, "low")
    assert len(model.requests) == 1


def test_nothing_is_remembered_from_a_failed_request():
    model = Model(NO_TEMPERATURE, (lambda body: "temperature" not in body, _openai("other")))
    memory = CapabilityMemory()
    with pytest.raises(LLMError):
        model.client(memory=memory).parse("m", MESSAGES, SessionTitle, None)
    assert memory.get(ENDPOINT.base_url, "m") is None


def test_only_the_rejected_effort_is_left_out():
    model = Model((lambda body: body.get("reasoning_effort") == "medium", EFFORT))
    client = model.client()
    client.parse("m", MESSAGES, SessionTitle, "medium")
    client.parse("m", MESSAGES, SessionTitle, "low")
    client.parse("m", MESSAGES, SessionTitle, "medium")
    assert [body.get("reasoning_effort") for body in model.requests] == ["medium", None, "low", None]


def test_memory_is_shared_by_clients_and_separate_per_model_and_address():
    memory = CapabilityMemory()
    model = Model(NO_TEMPERATURE)
    model.client(memory=memory).parse("m", MESSAGES, SessionTitle, None)
    model.requests.clear()
    model.client(memory=memory).parse("m", MESSAGES, SessionTitle, None)
    assert len(model.requests) == 1
    model.client(memory=memory).parse("other", MESSAGES, SessionTitle, None)
    model.client(replace(ENDPOINT, base_url="https://b.example.com/"), memory).parse("m", MESSAGES, SessionTitle, None)
    assert len(model.requests) == 5


def test_memory_is_limited(monkeypatch):
    monkeypatch.setattr(capabilities_module, "MAX_REMEMBERED", 2)
    memory = CapabilityMemory()
    for model in "abc":
        memory.set("url", model, Capabilities(temperature=False))
    assert [memory.get("url", model) is None for model in "abc"] == [True, False, False]


def test_stream_is_adapted():
    model = Model(NO_EFFORT)
    assert list(model.client().stream("m", MESSAGES, "low")) == [ANSWER]
    assert [body.get("reasoning_effort") for body in model.requests] == ["low", None]


@pytest.mark.parametrize(
    ("rejections", "response_format"), [((NO_SCHEMA,), {"type": "json_object"}), ((NO_SCHEMA, NO_OBJECT), None)]
)
def test_weaker_format_has_the_schema_in_the_prompt(rejections, response_format):
    model = Model(*rejections, answers=['```json\n{"title": "T"}\n```'])
    assert model.client().parse("m", MESSAGES, SessionTitle, None).title == "T"
    body = model.requests[-1]
    assert body.get("response_format") == response_format
    assert body["messages"][0]["content"].startswith("Name it.\n\nAnswer only with one JSON object")
    assert '"additionalProperties": false' in body["messages"][0]["content"]
    assert body["messages"][1:] == MESSAGES[1:]


def test_schema_without_a_system_message():
    model = Model(NO_SCHEMA)
    model.client().parse("m", MESSAGES[1:], SessionTitle, None)
    assert [message["role"] for message in model.requests[-1]["messages"]] == ["system", "user"]


@pytest.mark.parametrize("first", ['{"name": "T"}', "Sorry", ""])
def test_invalid_answer_in_a_weaker_format_is_requested_once_more(first):
    model = Model(NO_SCHEMA, answers=[first, ANSWER])
    assert model.client().parse("m", MESSAGES, SessionTitle, None).title == "T"
    added = model.requests[-1]["messages"][2:]
    assert [message["content"] for message in added[:-1]] == ([first] if first else [])
    assert "does not match the JSON schema" in added[-1]["content"]


def test_second_invalid_answer_is_an_error():
    model = Model(NO_SCHEMA, answers=["Sorry"])
    with pytest.raises(LLMError, match=NOT_USABLE):
        model.client().parse("m", MESSAGES, SessionTitle, None)
    assert len(model.requests) == 3


def test_repetitions_share_the_time_limit():
    model = Model(NO_SCHEMA, answers=["Sorry"])
    timeouts = []

    def handle(request):
        timeouts.append(request.extensions["timeout"]["write"])
        return model.handle(request)

    with pytest.raises(LLMError):
        OpenAICompatibleClient(ENDPOINT, httpx2.MockTransport(handle)).parse("m", MESSAGES, SessionTitle, None)
    assert timeouts == sorted(set(timeouts), reverse=True)


def test_claude_api_is_used_without_the_rejected_parameters():
    endpoint = replace(ENDPOINT, capabilities=PROVIDERS["anthropic"].capabilities)
    model = Model(NO_TEMPERATURE, NO_SCHEMA, NO_OBJECT)
    model.client(endpoint).parse("m", MESSAGES, SessionTitle, None)
    assert [body.get("response_format", {}).get("type") for body in model.requests] == ["json_schema", None]
    assert "temperature" not in model.requests[0]
