"""Background thread for the desktop that creates the learning focus while the app runs."""

import logging
import threading
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime

from jl_teacher.db import connect
from jl_teacher.runtime import RuntimeHolder
from jl_teacher.services.reminders import run_due
from jl_teacher.services.schedule import Schedule

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 60.0


def check(runtime: RuntimeHolder, prepare: Callable[[], object] = lambda: None) -> None:
    """Create the learning focus if it is due.

    Args:
        runtime: Provides the settings and clients.
        prepare: Called before a learning focus is created.
    """
    current = runtime.current()
    settings = current.settings
    if not settings.reminders.is_on:
        return
    schedule = Schedule(settings.reminders, settings.has_alerts)
    with closing(connect(settings.db_path)) as conn:
        outcome = run_due(conn, current.assistant(), schedule, datetime.now(UTC), prepare)
    if outcome.summary:
        logger.info("Learning focus %d is up to date", outcome.summary["id"])


def _run(runtime: RuntimeHolder, prepare: Callable[[], object], stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            check(runtime, prepare)
        except Exception as exc:  # pylint: disable=broad-exception-caught  # the next check may work
            logger.exception("The learning focus could not be created: %s", exc)
        stop.wait(INTERVAL_SECONDS)


def start_reminders(runtime: RuntimeHolder, prepare: Callable[[], object] = lambda: None) -> threading.Event:
    """Check now and then every minute, see `check`.

    Args:
        runtime: Provides the settings and clients.
        prepare: As for `check`.

    Returns:
        An event. Setting it ends the thread, which also ends with the process.
    """
    stop = threading.Event()
    threading.Thread(target=_run, args=(runtime, prepare, stop), name="reminders", daemon=True).start()
    return stop
