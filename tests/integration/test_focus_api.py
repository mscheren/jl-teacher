"""Learning focus API"""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.transfer import import_sessions
from jl_teacher.services.titles import PLACEHOLDER_NAMES
from jl_teacher.web.cancellation import CANCELLED, EXTENSION_KEY, REQUEST_ID_HEADER
from tests.fakes import LEARNER_TEXT, UNAVAILABLE, learning_focus


@pytest.fixture
def corrected(client) -> int:
    """A session with a corrected text."""
    session_id = client.post("/api/sessions", json={"kind": "correction"}).get_json()["session"]["id"]
    client.post(f"/api/sessions/{session_id}/correction", json={"text": LEARNER_TEXT})
    return session_id


@pytest.fixture
def answers(llm, corrected):
    """The model refers to the session with the corrected text."""
    llm.responses[type(learning_focus())] = lambda: learning_focus(corrected)


def test_no_report_and_no_sessions(client, llm, settings):
    empty = {"reports": [], "report": None, "sources": [], "states": {}, "days": settings.focus.days}
    assert client.get("/api/focus").get_json() == empty
    assert client.post("/api/focus").get_json() == {**empty, "status": "no_sessions"}
    assert not llm.calls


def test_create_and_read(client, corrected, answers):
    created = client.post("/api/focus").get_json()
    report = created["report"]
    assert (created["status"], report["title"]) == ("new", "Particles and past forms")
    assert created["sources"] == [
        {"id": corrected, "kind": "correction", "name": "昨日学校行かないでした。 犬を持っています。"}
    ]
    entry = {"id": report["id"], "created_at": report["created_at"], "title": report["title"]}
    assert created["reports"] == [entry]
    assert {**client.get("/api/focus").get_json(), "status": "new"} == created
    assert client.get(f"/api/focus/{report['id']}").get_json()["report"] == report
    assert client.get("/api/focus/99").status_code == 404


def test_latest_entry(client, corrected, answers):
    assert client.get("/api/focus/latest").get_json() == {"report": None}
    [entry] = client.post("/api/focus").get_json()["reports"]
    assert client.get("/api/focus/latest").get_json() == {"report": entry}


def test_simultaneous_requests_cost_one(app, llm, corrected):
    entered, release = threading.Event(), threading.Event()

    def answer():
        entered.set()
        assert release.wait(10)
        return learning_focus(corrected)

    llm.responses[type(learning_focus())] = answer
    count = len(llm.calls)
    with ThreadPoolExecutor() as pool:
        first = pool.submit(lambda: app.test_client().post("/api/focus").get_json())
        assert entered.wait(10)
        second = pool.submit(lambda: app.test_client().post("/api/focus").get_json())
        release.set()
        assert first.result(10)["reports"] == second.result(10)["reports"]
    assert len(llm.calls) == count + 1


def test_unchanged(client, llm, corrected, answers):
    first = client.post("/api/focus").get_json()
    count = len(llm.calls)
    assert client.post("/api/focus").get_json() == {**first, "status": "unchanged"}
    assert len(llm.calls) == count


def _assess(client, report, point, state):
    return client.put(f"/api/focus/{report['id']}/points/{point.get('uid', 'x')}", json={"state": state})


def test_assess_points(client, llm, corrected, answers):
    report = client.post("/api/focus").get_json()["report"]
    first, second = report["result"]["points"]
    assert first["uid"] != second["uid"]
    _assess(client, report, first, "known")
    answer = _assess(client, report, second, "wrong").get_json()
    assert answer["states"] == {first["uid"]: "known", second["uid"]: "wrong"}
    assert _assess(client, report, first, "open").get_json()["states"][first["uid"]] == "open"
    client.delete(f"/api/sessions/{corrected}")
    assert client.get("/api/focus").get_json()["states"] == {first["uid"]: "open", second["uid"]: "wrong"}


def test_assessed_points_are_hidden_sessions(client, llm, conn, corrected, answers):
    created = client.post("/api/focus").get_json()
    count = len(llm.calls)
    _assess(client, created["report"], created["report"]["result"]["points"][0], "dismissed")
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE kind = 'point'").fetchone()[0] == 1
    assert client.get("/api/sessions?kind=point").status_code == 400
    assert [item["id"] for item in client.get("/api/sessions?kind=correction").get_json()["sessions"]] == [corrected]
    assert client.post("/api/focus").get_json()["status"] == "unchanged"
    assert len(llm.calls) == count


def test_invalid_assessments(client, conn, answers):
    report = client.post("/api/focus").get_json()["report"]
    [point, _] = report["result"]["points"]
    assert _assess(client, report, point, "other").status_code == 400
    assert _assess(client, report, point, None).status_code == 400
    assert _assess(client, report, {"uid": "0" * 32}, "known").status_code == 404
    assert _assess(client, {"id": 99}, point, "known").status_code == 404
    conn.execute("UPDATE focus_reports SET result = json_remove(result, '$.points[0].uid', '$.points[1].uid')")
    conn.commit()
    assert _assess(client, report, {}, "known").status_code == 404
    assert client.get("/api/focus").get_json()["states"] == {}


def test_point_about_rejected_corrections_is_wrong(client, corrected, answers):
    report = client.post("/api/focus").get_json()["report"]
    first, second = report["result"]["points"]
    assert first["sessions"] == [corrected]
    segments = client.get(f"/api/sessions/{corrected}").get_json()["correction"]["segments"]
    edits = [index for index, segment in enumerate(segments) if segment["kind"] != "correct"]
    for index in edits:
        assert first["uid"] not in client.get("/api/focus").get_json()["states"]
        client.put(f"/api/sessions/{corrected}/correction/segments/{index}", json={"is_rejected": True})
    assert client.get("/api/focus").get_json()["states"][first["uid"]] == "wrong"
    assert _assess(client, report, first, "open").get_json()["states"][first["uid"]] == "open"  # shown again
    client.delete(f"/api/sessions/{corrected}")
    assert second["uid"] not in client.get("/api/focus").get_json()["states"]


def test_source_without_a_name(client, conn, corrected, answers):
    client.post("/api/focus")
    conn.execute("UPDATE sessions SET name = '', name_source = 'default'")
    conn.commit()
    [source] = client.get("/api/focus").get_json()["sources"]
    assert source["name"] == str(PLACEHOLDER_NAMES[Kind.CORRECTION])


def test_deleted_source_session(client, corrected, answers):
    client.post("/api/focus")
    client.delete(f"/api/sessions/{corrected}")
    assert client.get("/api/focus").get_json()["sources"] == [{"id": corrected, "kind": None, "name": None}]
    created = client.post("/api/focus").get_json()
    assert (created["status"], len(created["reports"])) == ("no_sessions", 1)
    assert created["report"]["title"] == "Particles and past forms"


def test_failed_request_gives_a_local_summary(client, llm, corrected):
    llm.fail = {"LearningFocus"}
    created = client.post("/api/focus").get_json()
    assert (created["status"], created["report"]["source"]) == ("new", "local")
    assert created["report"]["result"]["problem"] == UNAVAILABLE


@pytest.mark.parametrize("is_sent", [False, True])
def test_cancelled_request_stores_nothing(client, app, llm, corrected, is_sent):
    cancel = app.extensions[EXTENSION_KEY].cancel

    def answer():
        cancel("request-1")
        return learning_focus()

    llm.responses[type(learning_focus())] = answer
    if not is_sent:
        cancel("request-1")
    response = client.post("/api/focus", headers={REQUEST_ID_HEADER: "request-1"})
    assert (response.status_code, response.get_json()) == (409, {"error": str(CANCELLED)})
    assert client.get("/api/focus").get_json()["reports"] == []


def test_export_contains_the_reports_but_the_import_ignores_them(client, settings, corrected, answers, tmp_path):
    client.post("/api/focus")
    file = tmp_path / "export.db"
    response = client.get("/api/export")
    file.write_bytes(response.data)
    response.close()
    assert "行かないでした".encode() in file.read_bytes()
    client.delete(f"/api/sessions/{corrected}")
    assert import_sessions(settings.db_path, file) == {"added": 1, "skipped": 0}
    assert len(client.get("/api/focus").get_json()["reports"]) == 1
