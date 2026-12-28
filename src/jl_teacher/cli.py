"""Console entry point: `uv run jl-teacher` starts the app (shortcut for `flask --app jl_teacher run`)."""

import argparse
import logging
import sys

from werkzeug.serving import is_running_from_reloader

from jl_teacher import create_app
from jl_teacher.config import ConfigError
from jl_teacher.db import MigrationError
from jl_teacher.reminder_thread import start_reminders
from jl_teacher.web import storage
from jl_teacher.web.common import runtime_holder
from jl_teacher.web.responses import LOCAL_HOSTS

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"  # local only: the app has no authentication
DEFAULT_PORT = 5001


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line (`--host`, `--port`, `--debug`).

    Args:
        argv: The arguments, by default the ones of the process.

    Returns:
        The values of `--host`, `--port` and `--debug`.
    """
    parser = argparse.ArgumentParser(prog="jl-teacher", description="Start the JL Teacher web app.")
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"interface to bind (default: {DEFAULT_HOST}); with any other than {' or '.join(LOCAL_HOSTS)} everyone in "
        "the network can read the sessions and use the quota of your API key",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port (default: {DEFAULT_PORT})")
    parser.add_argument("--debug", action="store_true", help="auto-reload and debugger (never on a shared network)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Start the development server.

    Args:
        argv: The arguments, by default the ones of the process.

    Returns:
        Exit code: 2 if the configuration is invalid, 1 if the database cannot be used (the server then does not start).
    """
    args = parse_args(argv)
    try:
        app = create_app()
    except ConfigError as exc:
        logger.error("Invalid configuration: %s", exc)
        return 2
    except MigrationError as exc:
        logger.error("%s", exc)
        return 1
    if args.host not in LOCAL_HOSTS:
        app.config["TRUSTED_HOSTS"] = None  # other devices use the name or address of this computer
    if not args.debug or is_running_from_reloader():  # with --debug, this process only starts another one
        synchronizer = storage.synchronizer(app)
        synchronizer.request()
        start_reminders(runtime_holder(app), synchronizer.run_and_wait)
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    sys.exit(main())
