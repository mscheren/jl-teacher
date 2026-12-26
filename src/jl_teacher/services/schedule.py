"""Times of the reminders. The local time counts, also after a change of the time zone or of daylight saving time."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Literal

from jl_teacher.settings_store import ReminderSettings


@dataclass(frozen=True, order=True)
class Event:
    """Something to do at a time. At the same time, the summary comes before the alert."""

    time: datetime  # in UTC
    order: int
    kind: Literal["summary", "alert"]


def _instant(day: date, clock: str, zone: tzinfo | None) -> datetime:
    """A local time in UTC. If it does not exist on this day, it is moved forward, if it occurs twice, the first counts.

    Without a zone, the one of the computer applies.
    """
    return datetime.combine(day, time.fromisoformat(clock), zone).astimezone(UTC)


def _events(settings: ReminderSettings, day: date, has_alerts: bool, zone: tzinfo | None) -> Iterator[Event]:
    """The events of a local day in their order."""
    if not settings.is_on or day.weekday() not in settings.weekdays:
        return
    events = {Event(_instant(day, settings.summary_time, zone), 0, "summary")}
    if has_alerts:
        events |= {Event(_instant(day, clock, zone), 1, "alert") for clock in settings.alert_times}
    yield from sorted(events)


def next_event(
    settings: ReminderSettings, after: datetime, *, has_alerts: bool, zone: tzinfo | None = None
) -> Event | None:
    """The first event after a time, None if the reminders are off.

    Args:
        settings: The schedule.
        after: A time with a time zone.
        has_alerts: False if the platform shows no notifications.
        zone: The local time zone. None: the one of the computer.
    """
    today = after.astimezone(zone).date()
    for days in range(8):
        for event in _events(settings, today + timedelta(days=days), has_alerts, zone):
            if event.time > after:
                return event
    return None


def due_events(
    settings: ReminderSettings, after: datetime, now: datetime, *, has_alerts: bool, zone: tzinfo | None = None
) -> list[Event]:
    """The events after a time up to now. Missed ones of earlier days are left out. See `next_event`."""
    today = now.astimezone(zone).date()
    return [event for event in _events(settings, today, has_alerts, zone) if after < event.time <= now]
