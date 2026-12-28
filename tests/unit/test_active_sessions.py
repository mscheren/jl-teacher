"""Sessions with a running request, which the synchronization leaves alone."""

import pytest
from flask import Flask, Response

from jl_teacher.web.active_sessions import ActiveSessions


@pytest.fixture
def active() -> ActiveSessions:
    return ActiveSessions()


@pytest.fixture
def client(active):
    app = Flask(__name__)
    app.before_request(active.begin)
    app.after_request(active.end_with)

    @app.route("/sessions/<int:session_id>", methods=["GET", "POST"])
    def session(session_id: int) -> str:
        return str(session_id in active)

    @app.post("/sessions/<int:session_id>/stream")
    def stream(session_id: int) -> Response:
        return Response(str(session_id in active) for _ in range(2))

    return app.test_client()


def test_only_changing_requests_count(client, active):
    assert client.post("/sessions/1").text == "True"
    assert client.get("/sessions/1").text == "False"
    assert 1 not in active


def test_streamed_request_ends_with_its_last_part(client, active):
    response = client.post("/sessions/1/stream", buffered=False)
    assert 1 in active
    assert 2 not in active
    assert response.text == "TrueTrue"
    response.close()
    assert 1 not in active
