"""Times of the reminders. The local time counts, also after a change of the time zone or of daylight saving time."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Literal

from jl_teacher.settings_store import ReminderSettings

WEEK = 8  # days, so that the same weekday is included twice


@dataclass(frozen=True, order=True)
class Event:
    """Something to do at a time. At the same time, the summary comes before the alert."""

    time: datetime  # in UTC
    order: int
    kind: Literal["summary", "alert"]


@dataclass(frozen=True)
class Schedule:
    """The events of the settings.

    Args:
        settings: The times and weekdays.
        has_alerts: False if the platform shows no notifications.
        zone: The local time zone. None: the one of the computer.
    """

    settings: ReminderSettings
    has_alerts: bool
    zone: tzinfo | None = None

    def _instant(self, day: date, clock: str) -> datetime:
        """A local time in UTC. One that does not exist is moved forward, of one that occurs twice the first counts."""
        return datetime.combine(day, time.fromisoformat(clock), self.zone).astimezone(UTC)

    def _events(self, day: date) -> list[Event]:
        """The events of a local day in their order."""
        if not self.settings.is_on or day.weekday() not in self.settings.weekdays:
            return []
        events = {Event(self._instant(day, self.settings.summary_time), 0, "summary")}
        if self.has_alerts:
            events |= {Event(self._instant(day, clock), 1, "alert") for clock in self.settings.alert_times}
        return sorted(events)

    def _day(self, now: datetime) -> date:
        return now.astimezone(self.zone).date()

    def upcoming(self, after: datetime) -> Iterator[Event]:
        """The events of the next week.

        Args:
            after: The time after which they start.

        Yields:
            The events in the order of their time, none if the reminders are off.
        """
        for days in range(WEEK):
            yield from (event for event in self._events(self._day(after) + timedelta(days=days)) if event.time > after)

    def due(self, after: datetime, now: datetime) -> list[Event]:
        """The events of today that have to be handled. Missed ones of earlier days are left out.

        Args:
            after: The time up to which all events were handled.
            now: The current time with a time zone.

        Returns:
            The events in the order of their time.
        """
        return [event for event in self._events(self._day(now)) if after < event.time <= now]

    def last_summary(self, now: datetime) -> datetime | None:
        """The latest time of a summary.

        Args:
            now: The current time with a time zone.

        Returns:
            The time, None if there was none in the last week.
        """
        for days in range(WEEK):
            for event in self._events(self._day(now) - timedelta(days=days)):
                if event.kind == "summary" and event.time <= now:
                    return event.time
        return None
