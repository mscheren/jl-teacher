"""Automatic creation of the learning focus: state in the database, run and background thread"""

import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from jl_teacher import reminder_thread
from jl_teacher.db import connect
from jl_teacher.repository import reminders as state
from jl_teacher.repository.focus import latest_entry, latest_report, list_reports
from jl_teacher.repository.messages import add_message
from jl_teacher.repository.sessions import Kind, create_session
from jl_teacher.runtime import Runtime, RuntimeHolder
from jl_teacher.services.correction import set_session_correction
from jl_teacher.services.reminders import run_summary
from jl_teacher.settings_store import ReminderSettings
from tests.fakes import LEARNER_TEXT, UNAVAILABLE, FakeDictionary, FakeLLMClient

BERLIN = ZoneInfo("Europe/Berlin")


def _at(text):
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN)


@pytest.fixture
def settings(settings):
    """Reminders with a summary at 06:00."""
    return replace(settings, reminders=ReminderSettings(is_on=True))


@pytest.fixture
def corrected(conn, settings):
    """A session with a corrected text."""
    session_id = create_session(conn, Kind.CORRECTION)
    set_session_correction(conn, FakeLLMClient(), settings, session_id, LEARNER_TEXT)
    conn.commit()
    return session_id


@pytest.fixture
def run(conn, llm, settings, corrected):
    """`run(time)` looks for a due summary. The last check was on 2026-12-20 at 12:00."""
    state.restart(conn, _at("2026-12-20T12:00"))
    conn.commit()
    return lambda time, **changes: run_summary(conn, llm, replace(settings, **changes), _at(time), BERLIN)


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


def test_first_check_and_changed_schedule_skip_the_past(conn, llm, settings, corrected):
    assert run_summary(conn, llm, settings, _at("2026-12-21T09:00"), BERLIN) is None
    assert run_summary(conn, llm, settings, _at("2026-12-22T06:00"), BERLIN)
    state.restart(conn, _at("2026-12-23T09:00"))
    assert run_summary(conn, llm, settings, _at("2026-12-23T09:01"), BERLIN) is None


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
    monkeypatch.setattr(llm, "parse", lambda *_args: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run("2026-12-21T07:00")
    assert run("2026-12-21T07:01") is None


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
