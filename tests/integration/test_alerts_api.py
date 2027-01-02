"""Alerts on the settings page: alarms and question after a change, problems, system settings"""

import pytest

from jl_teacher import create_app
from tests.fakes import FakeAlerts


@pytest.fixture
def platform():
    return FakeAlerts()


@pytest.fixture
def client(settings, llm, dictionary, synthesizer, transcriber, platform):
    return create_app(settings, llm, dictionary, synthesizer, transcriber, alerts=platform).test_client()


def _save(client, **reminders):
    body = {
        "language": None,
        "level": "N2",
        "provider": "gemini",
        "llm": {},
        "speech": {},
        "learner": {},
        "focus": {},
        "reminders": reminders,
    }
    response = client.put("/api/settings", json=body)
    assert response.status_code == 200
    return response.get_json()


def test_alarms_follow_the_settings(client, platform):
    assert client.get("/api/settings").get_json()["has_alerts"]
    _save(client)
    assert (platform.events, platform.questions) == ([], 0)
    _save(client, is_on=True, is_exact=True)
    assert (len(platform.events) > 0, platform.is_exact, platform.questions) == (True, True, 1)
    _save(client, is_on=True, summary_time="05:00")
    assert (platform.is_exact, platform.questions) == (False, 1)
    client.post("/api/settings/reset")
    assert platform.events == []


def test_failed_alarms_do_not_prevent_saving(client, platform, caplog):
    platform.fail = True
    assert _save(client, is_on=True)["reminders"]["is_on"]
    assert "The question about notifications failed" in caplog.text


def test_problems(client, platform):
    assert client.get("/api/alerts").get_json() == {"problems": []}
    _save(client, is_on=True)
    assert client.get("/api/alerts").get_json() == {"problems": ["notifications", "battery"]}
    assert client.post("/api/alerts/battery").status_code == 204
    assert client.post("/api/alerts/other").status_code == 404
    assert platform.opened == ["battery"]


def test_platform_without_alerts(app):
    client = app.test_client()
    assert client.get("/api/alerts").get_json() == {"problems": []}
    assert client.post("/api/alerts/battery").status_code == 404
