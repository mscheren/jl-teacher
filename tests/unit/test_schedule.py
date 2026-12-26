"""Times of the reminders. 2026-03-29 and 2026-10-25 are the changes of daylight saving time in Berlin."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from jl_teacher.services.schedule import due_events, next_event
from jl_teacher.settings_store import ReminderSettings

BERLIN = ZoneInfo("Europe/Berlin")
TOKYO = ZoneInfo("Asia/Tokyo")


def _at(text, zone=BERLIN):
    return datetime.fromisoformat(text).replace(tzinfo=zone)


def _next(after, zone=BERLIN, has_alerts=True, **values):
    event = next_event(ReminderSettings(is_on=True, **values), _at(after, zone), has_alerts=has_alerts, zone=zone)
    return f"{event.kind} {event.time.astimezone(zone):%m-%d %H:%M}"


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ("2026-12-21T05:59", "summary 12-21 06:00"),
        ("2026-12-21T06:00", "alert 12-21 08:00"),
        ("2026-12-21T07:59:59", "alert 12-21 08:00"),
        ("2026-12-21T08:00", "summary 12-22 06:00"),
        ("2026-12-31T23:00", "summary 01-01 06:00"),
    ],
)
def test_next_event(after, expected):
    assert _next(after) == expected


def test_weekdays():
    # 2026-12-21 is a Monday
    assert _next("2026-12-21T09:00", weekdays=(0,)) == "summary 12-28 06:00"
    assert _next("2026-12-21T09:00", weekdays=(4, 2)) == "summary 12-23 06:00"
    assert _next("2026-12-21T05:00", weekdays=(6,)) == "summary 12-27 06:00"


def test_several_alerts_in_any_order():
    alerts = ("20:00", "07:00", "20:00", "05:00")
    times = ["2026-12-21T00:00", "2026-12-21T05:00", "2026-12-21T06:00", "2026-12-21T07:00", "2026-12-21T20:00"]
    assert [_next(after, alert_times=alerts) for after in times] == [
        "alert 12-21 05:00",
        "summary 12-21 06:00",
        "alert 12-21 07:00",
        "alert 12-21 20:00",
        "alert 12-22 05:00",
    ]


def test_summary_comes_before_an_alert_at_the_same_time():
    settings = ReminderSettings(is_on=True, summary_time="08:00")
    events = due_events(settings, _at("2026-12-21T00:00"), _at("2026-12-21T08:00"), has_alerts=True, zone=BERLIN)
    assert [event.kind for event in events] == ["summary", "alert"]


def test_no_events():
    assert next_event(ReminderSettings(), datetime.now(UTC), has_alerts=True) is None
    assert _next("2026-12-21T06:00", has_alerts=False) == "summary 12-22 06:00"


def test_time_that_does_not_exist_is_moved_forward():
    assert _next("2026-03-29T00:00", summary_time="02:30") == "summary 03-29 03:30"
    assert _next("2026-03-29T03:30", summary_time="02:30", has_alerts=False) == "summary 03-30 02:30"


def test_time_that_occurs_twice_is_used_once():
    settings = ReminderSettings(is_on=True, summary_time="02:30")
    first = next_event(settings, _at("2026-10-25T00:00"), has_alerts=False, zone=BERLIN)
    assert first.time == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
    second = next_event(settings, first.time, has_alerts=False, zone=BERLIN)
    assert second.time == datetime(2026, 10, 26, 1, 30, tzinfo=UTC)


def test_change_of_the_time_zone():
    settings = ReminderSettings(is_on=True)
    after = _at("2026-12-21T05:00")
    assert next_event(settings, after, has_alerts=True, zone=BERLIN).time.hour == 5
    event = next_event(settings, after, has_alerts=True, zone=TOKYO)
    assert event.time.astimezone(TOKYO).isoformat() == "2026-12-22T06:00:00+09:00"


@pytest.mark.parametrize(
    ("after", "now", "expected"),
    [
        ("2026-12-21T05:00", "2026-12-21T05:59", []),
        ("2026-12-21T05:00", "2026-12-21T06:00", ["summary"]),
        ("2026-12-21T06:00", "2026-12-21T07:00", []),
        ("2026-12-21T05:00", "2026-12-21T21:00", ["summary", "alert"]),
        ("2026-12-18T05:00", "2026-12-21T07:00", ["summary"]),
        ("2026-12-18T05:00", "2026-12-21T05:00", []),
    ],
)
def test_due_events(after, now, expected):
    events = due_events(ReminderSettings(is_on=True), _at(after), _at(now), has_alerts=True, zone=BERLIN)
    assert [event.kind for event in events] == expected


def test_time_zone_of_the_computer():
    settings = ReminderSettings(is_on=True)
    event = next_event(settings, datetime.now(UTC), has_alerts=False)
    assert event.time.astimezone().strftime("%H:%M") == "06:00"
