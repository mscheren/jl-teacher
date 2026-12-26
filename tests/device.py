"""An app instance as one of several devices with a common storage."""

from jl_teacher import create_app
from jl_teacher.web.storage import synchronizer
from tests.fakes import LEARNER_TEXT, FakeDictionary


class Device:
    """An app with its own database."""

    def __init__(self, settings, llm):
        self.settings, self.llm = settings, llm
        self.app = create_app(settings, llm, FakeDictionary())
        self.client = self.app.test_client()

    def add(self, text=LEARNER_TEXT):
        session_id = self.client.post("/api/sessions", json={"kind": "correction"}).get_json()["session"]["id"]
        assert self.client.post(f"/api/sessions/{session_id}/correction", json={"text": text}).status_code == 200
        return session_id

    def ids(self):
        return [item["id"] for item in self.client.get("/api/sessions?kind=correction").get_json()["sessions"]]

    def names(self):
        sessions = self.client.get("/api/sessions?kind=correction").get_json()["sessions"]
        return sorted(item["name"] for item in sessions)

    def rename(self, session_id, name):
        assert self.client.patch(f"/api/sessions/{session_id}", json={"name": name}).status_code == 200

    def connect(self, folder):
        response = self.client.put("/api/storage", json={"type": "folder", "path": str(folder)})
        self.wait()
        return response

    def wait(self):
        """Wait until nothing runs."""
        service = synchronizer(self.app)
        with service._condition:
            assert service._condition.wait_for(
                lambda: service._started == service._finished and service._due is None, 10
            )

    def sync(self, **body):
        assert self.client.post("/api/storage/sync", json=body).status_code == 202
        self.wait()
        return self.state()

    def state(self, since=None):
        return self.client.get("/api/storage" + (f"?since={since}" if since is not None else "")).get_json()
