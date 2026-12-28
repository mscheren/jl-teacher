"""Settings that change while the app runs, and the app without an API key."""

import io
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

from jl_teacher import create_app
from jl_teacher.llm.transport import NO_API_KEY
from jl_teacher.runtime import Runtime, RuntimeHolder
from jl_teacher.web.common import RUNTIME_KEY
from tests.fakes import LEARNER_TEXT, PNG, WEBM, FakeDictionary, FakeLLMClient, FakeTranscriber, with_models


class RecordingClient(FakeLLMClient):
    """Remembers the models it was called with."""

    def __init__(self) -> None:
        super().__init__(stream_text="One two three")
        self.models: list[str] = []
        self.on_piece: Callable[[], None] = lambda: None

    def parse(self, model, *args, **kwargs):
        self.models.append(model)
        return super().parse(model, *args, **kwargs)

    def stream(self, model, *args, **kwargs) -> Iterator[str]:
        self.models.append(model)
        for piece in super().stream(model, *args, **kwargs):
            yield piece
            self.on_piece()


def _session(client, kind: str) -> int:
    return client.post("/api/sessions", json={"kind": kind}).get_json()["session"]["id"]


def test_running_answer_keeps_its_settings(settings):
    """The answer and the name inferred after it belong to one request."""
    app = create_app(settings, FakeLLMClient(), FakeDictionary(), transcriber=FakeTranscriber())
    clients: list[RecordingClient] = []

    def build(current):
        clients.append(RecordingClient())
        return Runtime(current, clients[-1], FakeTranscriber(), FakeDictionary())

    used = [with_models(settings, chat={"model": "old"})]
    holder = RuntimeHolder(lambda: used[-1], build)
    app.extensions[RUNTIME_KEY] = holder

    def change_settings():
        if len(clients) == 1:
            used.append(with_models(settings, chat={"model": "new"}))
            holder.replace()

    clients[0].on_piece = change_settings
    client = app.test_client()
    session_id = _session(client, "kanji")
    for _ in range(2):
        answer = client.post(f"/api/sessions/{session_id}/messages", data={"content": "Hi"}).get_data(as_text=True)
        assert '"type": "done"' in answer
    assert clients[0].models == ["old", "old"]
    assert clients[1].models == ["new"]


def test_failed_replacement_keeps_the_runtime(settings):
    used = [settings]

    def build(current):
        if current.models["chat"].model == "broken":
            raise ValueError
        return Runtime(current, FakeLLMClient(), FakeTranscriber(), FakeDictionary())

    holder = RuntimeHolder(lambda: used[-1], build)
    before = holder.current()
    used.append(with_models(settings, chat={"model": "broken"}))
    with pytest.raises(ValueError):
        holder.replace()
    assert holder.current() is before


@pytest.fixture
def client(settings):
    """The app without an API key and with the real clients. They must not send anything."""
    return create_app(replace(settings, llm_api_key="", speech_api_key="")).test_client()


@pytest.mark.parametrize(
    ("kind", "path", "body"),
    [
        ("kanji", "render", lambda: {"data": {"image": (io.BytesIO(PNG), "a.png")}}),
        ("correction", "correction", lambda: {"json": {"text": LEARNER_TEXT}}),
        ("conversation", "turns", lambda: {"json": {"text": LEARNER_TEXT}}),
    ],
)
def test_functions_without_a_key(client, kind, path, body):
    response = client.post(f"/api/sessions/{_session(client, kind)}/{path}", **body())
    assert (response.status_code, response.get_json()) == (502, {"error": str(NO_API_KEY)})


def test_chat_and_speech_input_without_a_key(client):
    answer = client.post(f"/api/sessions/{_session(client, 'kanji')}/messages", data={"content": "Hi"})
    assert str(NO_API_KEY) in answer.get_data(as_text=True)
    response = client.post("/api/transcriptions", data={"audio": (io.BytesIO(WEBM), "a.webm")})
    assert (response.status_code, response.get_json()) == (502, {"error": str(NO_API_KEY)})
