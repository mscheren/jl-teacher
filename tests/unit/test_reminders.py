"""Automatic creation of the learning focus: state in the database, run and background thread"""

import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from jl_teacher import reminder_thread
from jl_teacher.db import connect
from jl_teacher.images import ImageData
from jl_teacher.llm.assistant import Assistant
from jl_teacher.repository import reminders as state
from jl_teacher.repository.focus import latest_entry, latest_report, list_reports
from jl_teacher.repository.messages import add_message
from jl_teacher.repository.points import set_state
from jl_teacher.repository.sessions import Kind, create_session, delete_session
from jl_teacher.runtime import Runtime, RuntimeHolder
from jl_teacher.services.correction import set_session_correction
from jl_teacher.services.impressions import add_photo
from jl_teacher.services.reminders import planned_events, run_due
from jl_teacher.services.schedule import Schedule
from jl_teacher.settings_store import ReminderSettings
from tests.fakes import LEARNER_TEXT, PNG, UNAVAILABLE, FakeDictionary, FakeLLMClient

BERLIN = ZoneInfo("Europe/Berlin")
TIMES = {"summary_time": "06:00", "alert_times": ("08:00",)}


def _at(text):
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN)


def _schedule(has_alerts=True, **values):
    return Schedule(ReminderSettings(**{"is_on": True, **TIMES, **values}), has_alerts, BERLIN)


@pytest.fixture
def settings(settings):
    """Reminders with a summary at 06:00."""
    return replace(settings, reminders=ReminderSettings(is_on=True, **TIMES))


@pytest.fixture
def corrected(conn, settings):
    """A session with a corrected text."""
    session_id = create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, Assistant(FakeLLMClient(), settings), session_id, LEARNER_TEXT)
    conn.commit()
    return session_id


@pytest.fixture
def run(conn, llm, settings, corrected):
    """`run(time)` returns the summary of a run. The last one was on 2026-12-20 at 12:00."""
    state.restart(conn, _at("2026-12-20T12:00"))
    conn.commit()
    return lambda time: run_due(conn, Assistant(llm, settings), _schedule(has_alerts=False), _at(time)).summary


@pytest.fixture
def alert(conn, llm, settings, run):
    """`alert(time)` returns the title of the alert of a run, None without one."""

    def run_alert(time, **values):
        report = run_due(conn, Assistant(llm, settings), _schedule(**values), _at(time)).alert
        return report and report["title"]

    return run_alert


def test_summary_is_created_once_after_its_time(conn, llm, run):
    assert run("2026-12-21T05:59") is None
    assert not llm.calls
    report = run("2026-12-21T09:30")
    assert report == latest_report(conn)
    assert len(llm.calls) == 1
    assert run("2026-12-21T09:31") is None
    assert run("2026-12-21T23:59") is None


def test_missed_days_give_one_summary(conn, llm, run):
    assert run("2026-12-24T07:00")
    assert len(llm.calls) == 1
    assert len(list_reports(conn)) == 1


def test_missed_time_of_an_earlier_day_is_dropped(llm, run):
    assert run("2026-12-24T05:00") is None
    assert not llm.calls


def test_nothing_new_costs_no_request(conn, llm, run):
    first = run("2026-12-21T06:00")
    assert run("2026-12-22T06:00") == first
    assert len(llm.calls) == 1
    assert latest_entry(conn) == {name: first[name] for name in ("id", "created_at", "title")}


def test_first_check_and_changed_schedule_skip_the_past(conn, run):
    conn.execute("DELETE FROM reminder_state")
    assert run("2026-12-21T09:00") is None
    assert run("2026-12-22T06:00")
    state.restart(conn, _at("2026-12-23T09:00"))
    assert run("2026-12-23T09:01") is None


def test_small_steps_back_of_the_clock_repeat_nothing(conn, llm, corrected, run):
    assert run("2026-12-21T06:00:00.500")
    add_message(conn, corrected, "user", "なぜですか。")  # a second run would send a request for the new content
    assert run("2026-12-21T05:59:59.300") is None
    assert run("2026-12-21T06:00:01") is None
    now = _at("2026-12-22T06:00:01")
    after = state.checked_until(conn, now)
    assert state.claim(conn, after, now)
    assert not state.claim(conn, after, now - timedelta(seconds=1.2))
    assert len(llm.calls) == 1


def test_clock_that_was_wrong(conn, run):
    state.restart(conn, _at("2030-01-01T00:00"))
    assert run("2026-12-21T07:00") is None
    assert run("2026-12-22T07:00")


def test_only_one_process_creates_the_summary(conn, settings, llm, run):
    now = _at("2026-12-21T07:00")
    after = state.checked_until(conn, now)
    with connect(settings.db_path) as other:
        assert state.claim(other, after, now)
    other.close()
    assert run("2026-12-21T07:01") is None
    assert not llm.calls
    assert run("2026-12-21T07:11"), "the other process has ended without a result"


def test_changed_schedule_while_a_summary_is_created(conn):
    start, changed = _at("2026-12-21T07:00"), _at("2026-12-21T07:01")
    assert state.claim(conn, state.checked_until(conn, start), start)
    state.restart(conn, changed)
    state.finish(conn, start)
    assert state.checked_until(conn, _at("2026-12-21T08:00")) == changed


def test_failed_request_gives_a_local_summary(llm, run):
    llm.fail = {"LearningFocus"}
    report = run("2026-12-21T07:00")
    assert (report["source"], report["result"]["problem"]) == ("local", UNAVAILABLE)
    assert run("2026-12-21T07:01") is None


def test_unexpected_error_is_not_repeated(monkeypatch, llm, run):
    monkeypatch.setattr(llm, "parse", lambda *_args, **_options: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run("2026-12-21T07:00")
    assert run("2026-12-21T07:01") is None


def test_alert_shows_the_summary_of_the_day(llm, alert):
    title = "Particles and past forms"
    assert alert("2026-12-21T06:00") is None
    assert alert("2026-12-21T08:10") == title
    assert alert("2026-12-21T08:11") is None
    assert len(llm.calls) == 1


def test_missed_summary_and_alerts_give_one_alert(llm, alert):
    assert alert("2026-12-21T21:00", alert_times=("08:00", "19:00")) == "Particles and past forms"
    assert len(llm.calls) == 1


def test_alert_without_new_sessions(conn, alert):
    assert alert("2026-12-21T09:00")
    conn.execute("UPDATE focus_reports SET created_at = '2026-12-21 08:00:00'")
    assert alert("2026-12-22T09:00") is None
    assert alert("2026-12-23T09:00", skip_unchanged=False) == "Particles and past forms"


def test_alert_shows_a_report_created_at_the_time_of_the_summary(conn, alert):
    assert alert("2026-12-21T09:00")
    conn.execute("UPDATE focus_reports SET created_at = '2026-12-22 05:00:00'")  # 06:00 in Berlin
    assert alert("2026-12-22T09:00") == "Particles and past forms"


def test_alert_names_only_open_points(conn, alert):
    assert alert("2026-12-21T09:00") == "Particles and past forms"
    first, second = latest_report(conn)["result"]["points"]
    set_state(conn, first["uid"], first, "known")
    assert alert("2026-12-22T09:00", skip_unchanged=False) == second["topic"]
    set_state(conn, second["uid"], second, "wrong")
    assert alert("2026-12-23T09:00", skip_unchanged=False) is None
    for point in (first, second):
        set_state(conn, point["uid"], point, "open")
    assert alert("2026-12-24T09:00", skip_unchanged=False) == "Particles and past forms"


def test_no_alert_without_a_report(conn, corrected, alert):
    delete_session(conn, corrected)
    assert alert("2026-12-21T09:00", skip_unchanged=False) is None


def _planned(conn, now, **values):
    events = planned_events(conn, _schedule(**values), _at(now))
    return [f"{event.kind} {event.time.astimezone(BERLIN):%m-%d %H:%M}" for event in events]


def test_planned_events_end_with_an_alert(conn):
    state.restart(conn, _at("2026-12-21T05:00"))
    assert _planned(conn, "2026-12-21T05:01") == ["summary 12-21 06:00", "alert 12-21 08:00"]
    assert _planned(conn, "2026-12-21T05:01", alert_times=("05:30",)) == ["alert 12-21 05:30"]
    assert _planned(conn, "2026-12-21T07:00") == ["summary 12-21 06:00", "alert 12-21 08:00"], "missed"
    assert _planned(conn, "2026-12-21T09:00") == ["summary 12-21 06:00", "alert 12-21 08:00"], "missed"
    assert _planned(conn, "2026-12-22T05:00") == ["summary 12-22 06:00", "alert 12-22 08:00"], (
        "earlier days are dropped"
    )
    state.restart(conn, _at("2026-12-21T07:00"))
    assert _planned(conn, "2026-12-21T07:01") == ["alert 12-21 08:00"]
    assert planned_events(conn, Schedule(ReminderSettings(), True, BERLIN), _at("2026-12-21T05:00")) == []


class _Holder(RuntimeHolder):
    """Counts the checks. The first one fails, `has_checked` is set during the third one."""

    def __init__(self, settings, llm):
        runtime = Runtime(settings=settings, llm=llm, transcriber=None, dictionary=FakeDictionary())
        super().__init__(lambda: settings, lambda _settings: runtime)
        self.checks = 0
        self.has_checked = threading.Event()

    def current(self):
        self.checks += 1
        if self.checks == 1:
            raise ValueError("first check")
        if self.checks == 3:
            self.has_checked.set()
        return super().current()


def test_thread_goes_on_after_an_error(monkeypatch, caplog, conn, settings, llm, corrected):
    now = datetime.now(UTC)
    clock = (now - timedelta(minutes=1)).astimezone()
    if clock.date() != now.astimezone().date():
        pytest.skip("yesterday does not count")
    state.restart(conn, now - timedelta(days=2))
    conn.commit()
    settings = replace(settings, reminders=ReminderSettings(is_on=True, summary_time=f"{clock:%H:%M}"))
    monkeypatch.setattr(reminder_thread, "INTERVAL_SECONDS", 0.01)
    holder = _Holder(settings, llm)
    stop = reminder_thread.start_reminders(holder)
    try:
        assert holder.has_checked.wait(10)
    finally:
        stop.set()
    assert "The learning focus could not be created: first check" in caplog.text
    assert len(llm.calls) == 1
    assert latest_report(conn)


def test_thread_does_nothing_if_the_reminders_are_off(settings, llm):
    holder = _Holder(replace(settings, reminders=ReminderSettings()), llm)
    holder.checks = 1
    reminder_thread.check(holder)
    assert not settings.db_path.exists()


def test_photos_are_read_before_a_summary(conn, llm, run):
    add_photo(conn, ImageData(PNG, "image/png"), "")
    conn.commit()
    run("2026-12-21T07:00")
    assert llm.kinds()[-2:] == ["parse:PhotoReading", "parse:LearningFocus"]
