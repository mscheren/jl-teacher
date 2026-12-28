"""Alarms and notifications for the learning focus, also while the app is closed. Only on Android so far."""

import json
import logging
import threading
from collections.abc import Callable, Sequence
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal, Protocol

from jl_teacher.db import connect
from jl_teacher.repository import reminders as state
from jl_teacher.runtime import RuntimeHolder
from jl_teacher.services.reminders import planned_events, run_due
from jl_teacher.services.schedule import Schedule

logger = logging.getLogger(__name__)

# What can prevent alerts: they are not allowed, not allowed on time, or the phone can stop the app to save energy
Problem = Literal["notifications", "exact", "battery"]
PROBLEMS: tuple[Problem, ...] = ("notifications", "exact", "battery")

_run_lock = threading.Lock()  # for all instances, because a job in the background creates its own


def _now() -> datetime:
    return datetime.now(UTC)


class AlertPlatform(Protocol):
    """The functions of the platform (Alerts.kt). It raises exceptions without a common type."""

    def schedule(self, events: str, is_exact: bool) -> None:
        """Start the app in the background at these times instead of the previous ones.

        Args:
            events: JSON list of [milliseconds since 1970, true if the event can wait for a network].
            is_exact: Be on time instead of saving energy.
        """

    def show(self, report_id: int, title: str, text: str, is_public: bool) -> None:
        """Show a notification that opens a report.

        Args:
            report_id: The id of the report.
            title: The first line.
            text: The content.
            is_public: False: the lock screen shows no content.
        """

    def problems(self) -> Sequence[str]:
        """The members of PROBLEMS that apply."""

    def ask(self) -> None:
        """Ask the user to allow notifications, if the platform still permits this question."""

    def open(self, problem: str) -> None:
        """Open the page of the system settings where the user can solve a problem.

        Args:
            problem: One of PROBLEMS.
        """


class Alerts:
    """Connects the schedule with the platform."""

    def __init__(self, platform: AlertPlatform, runtime: RuntimeHolder, prepare: Callable[[], object] = lambda: None):
        """`prepare` is called before a summary is created."""
        self._platform = platform
        self._runtime = runtime
        self._prepare = prepare

    def _schedule(self) -> Schedule:
        settings = self._runtime.current().settings
        return Schedule(settings.reminders, settings.has_alerts)

    def plan(self) -> None:
        """Set the alarms for the next events. Call it at the start and after a change of the settings."""
        current = self._runtime.current().settings
        with closing(connect(current.db_path)) as conn:
            events = planned_events(conn, self._schedule(), _now())
        times = [(int(event.time.timestamp() * 1000), event.kind == "summary") for event in events]
        try:
            self._platform.schedule(json.dumps(times), current.reminders.is_exact)
        except Exception as exc:  # pylint: disable=broad-exception-caught  # Java exceptions have no common Python type
            logger.exception("The alarms could not be set: %s", exc)

    def run(self) -> None:
        """Handle the events that are due, show the alert and set the next alarms. Several calls run in turn."""
        with _run_lock:
            try:
                self._run()
            finally:
                self.plan()

    def _run(self) -> None:
        current = self._runtime.current()
        with closing(connect(current.settings.db_path)) as conn:
            state.release(conn)  # the app has one process, so a claim that is left belongs to an ended one
            report = run_due(conn, current.assistant(), self._schedule(), _now(), self._prepare).alert
        if report:
            is_public = current.settings.reminders.show_text
            self._platform.show(report["id"], report["title"], report["notification"], is_public)

    def problems(self) -> list[Problem]:
        """What prevents the alerts that are switched on.

        Returns:
            The problems in a fixed order, empty if the reminders are off.
        """
        reminders = self._runtime.current().settings.reminders
        if not reminders.is_on:
            return []
        found = set(self._platform.problems())
        return [name for name in PROBLEMS if name in found and (name != "exact" or reminders.is_exact)]

    def ask(self) -> None:
        """Ask the user to allow notifications."""
        try:
            self._platform.ask()
        except Exception as exc:  # pylint: disable=broad-exception-caught  # Java exceptions have no common Python type
            logger.exception("The question about notifications failed: %s", exc)

    def open(self, problem: Problem) -> None:
        """Open the system settings for a problem.

        Args:
            problem: The problem to solve.
        """
        self._platform.open(problem)
