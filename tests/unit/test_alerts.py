"""Alarms and notifications with a fake platform, and the run in the background as on Android"""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from jl_teacher import alerts, create_app, mobile
from jl_teacher.llm.assistant import Assistant
from jl_teacher.repository import reminders as state
from jl_teacher.repository.focus import latest_report
from jl_teacher.repository.sessions import Kind, create_session
from jl_teacher.services.correction import set_session_correction
from jl_teacher.settings_store import ReminderSettings, SettingsStore, StoredSettings
from jl_teacher.web.common import ALERTS_KEY
from tests.fakes import LEARNER_TEXT, FakeLLMClient, FakeShell

TITLE = "Particles and past forms"


def _at(text):
    """A time in the zone of the computer."""
    return datetime.fromisoformat(text).astimezone()


def _ms(text):
    return int(_at(text).timestamp() * 1000)


@pytest.fixture
def shell():
    return FakeShell()


@pytest.fixture
def clock(monkeypatch):
    """`clock(time)` sets the present time of the alerts."""
    return lambda time: monkeypatch.setattr(alerts, "_now", lambda: _at(time))


@pytest.fixture
def store(settings, conn, clock):
    """`store(**reminders)` switches the reminders on. The last run was on 2026-12-20 at 12:00."""
    session_id = create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, Assistant(FakeLLMClient(), settings), session_id, LEARNER_TEXT)
    state.restart(conn, _at("2026-12-20T12:00"))
    conn.commit()

    def run(**values):
        reminders = ReminderSettings(is_on=True, **values)
        SettingsStore(settings.db_path.parent).save(StoredSettings(reminders=reminders))

    run()
    clock("2026-12-20T12:00")
    return run


@pytest.fixture
def run(settings, llm, shell, store, monkeypatch, tmp_path):
    """`run()` handles the reminders like the job on Android, without a server."""
    monkeypatch.setenv("SSL_CERT_FILE", "")  # restored after the test
    monkeypatch.setattr(mobile, "create_app", lambda settings, **kwargs: create_app(settings, llm, **kwargs))
    monkeypatch.setattr("jl_teacher.JotobaClient", lambda settings: settings)
    monkeypatch.setattr("jl_teacher.create_transcriber", lambda settings: None)
    bundle = tmp_path / "cacert.pem"
    bundle.touch()
    return lambda: mobile.run_reminders(str(settings.db_path.parent), str(bundle), shell)


def test_a_day(run, clock, shell, llm):
    run()
    assert shell.alerts.events == [(_ms("2026-12-21T06:00"), True), (_ms("2026-12-21T08:00"), False)]
    clock("2026-12-21T06:20")
    run()
    assert (len(llm.calls), shell.alerts.shown) == (1, [])
    assert shell.alerts.events == [(_ms("2026-12-21T08:00"), False)]
    clock("2026-12-21T08:05")
    run()
    [(report_id, title, text, is_public)] = shell.alerts.shown
    assert (report_id, title, is_public) == (1, TITLE, False)
    assert text
    assert shell.alerts.events == [(_ms("2026-12-22T06:00"), True), (_ms("2026-12-22T08:00"), False)]
    run()
    assert len(shell.alerts.shown) == len(llm.calls) == 1


def test_options_of_the_alerts(run, clock, shell, store):
    store(show_text=True, is_exact=True)
    clock("2026-12-21T09:00")
    run()
    assert shell.alerts.is_exact
    assert shell.alerts.shown[0][3]


def test_alert_without_a_network(run, clock, shell, llm):
    llm.fail = {"LearningFocus"}
    clock("2026-12-21T08:00")
    run()
    assert shell.alerts.shown[0][1] == "1 session in the last 7 days"


def test_job_that_was_ended_is_repeated(run, clock, conn, shell):
    assert state.claim(conn, _at("2026-12-20T12:00"), _at("2026-12-21T07:59"))
    conn.commit()
    clock("2026-12-21T08:00")
    run()
    assert shell.alerts.shown


def test_simultaneous_jobs_run_in_turn(run, clock, shell, llm, monkeypatch):
    clock("2026-12-21T08:00")
    entered, release = threading.Event(), threading.Event()
    parse = llm.parse

    def held_parse(*args, **options):
        entered.set()
        assert release.wait(10)
        return parse(*args, **options)

    monkeypatch.setattr(llm, "parse", held_parse)
    with ThreadPoolExecutor() as pool:
        jobs = [pool.submit(run)]
        assert entered.wait(10)
        jobs.append(pool.submit(run))
        release.set()
        for job in jobs:
            job.result(10)
    assert len(llm.calls) == len(shell.alerts.shown) == 1


def test_next_alarms_are_set_after_an_error(run, clock, shell, llm, monkeypatch):
    monkeypatch.setattr(llm, "parse", lambda *_args, **_options: 1 / 0)
    clock("2026-12-21T08:00")
    with pytest.raises(ZeroDivisionError):
        run()
    assert shell.alerts.events[0] == (_ms("2026-12-22T06:00"), True)


def test_failed_alarms_do_not_stop_the_app(run, clock, shell, conn, caplog):
    shell.alerts.fail = True
    run()
    assert "The alarms could not be set: java.lang.SecurityException" in caplog.text
    clock("2026-12-21T06:00")
    run()
    assert latest_report(conn)


def test_problems(settings, llm, shell, store):
    def problems():
        app = create_app(settings, llm, alerts=shell.alerts)
        return app.extensions[ALERTS_KEY].problems()

    assert problems() == ["notifications", "battery"]
    store(is_exact=True)
    assert problems() == ["notifications", "exact", "battery"]
    SettingsStore(settings.db_path.parent).save(StoredSettings())
    assert problems() == []
