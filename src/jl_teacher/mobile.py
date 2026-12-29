"""Entry point for the Android app: runs the web app in-process for the WebView (called from Kotlin via Chaquopy)."""

import logging
import os
import secrets
import socket
import threading
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import cast

from flask import Flask
from werkzeug.serving import BaseWSGIServer, make_server

from jl_teacher import create_app
from jl_teacher.alerts import Alerts
from jl_teacher.catalogue import supported_language
from jl_teacher.config import ConfigError, settings_from_mapping
from jl_teacher.shell import Shell, ShellSecretStore, open_browser
from jl_teacher.web.common import ALERTS_KEY
from jl_teacher.web.storage import synchronizer

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
DB_NAME = "app.db"
# Fixed, because the WebView keeps the theme choice per address including the port
PREFERRED_PORT = 47814
SYNC_SECONDS = 540.0  # Android ends a job after 10 minutes


@dataclass(frozen=True)
class _Running:
    app: Flask
    server: BaseWSGIServer
    thread: threading.Thread
    token: str

    def info(self) -> dict[str, int | str]:
        """What the shell needs to open the app.

        Returns:
            Port and access token.
        """
        return {"port": self.server.port, "token": self.token}


_lock = threading.Lock()
_state: dict[str, _Running] = {}  # at most one entry: the running server


def _listen() -> socket.socket:
    """Listen on PREFERRED_PORT, or on a free port if another app uses it."""
    for port in (PREFERRED_PORT, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
            sock.listen()
            return sock
        except OSError as exc:
            sock.close()
            logger.warning("Cannot listen on port %d: %s", port, exc)
    raise OSError(f"No free port on {HOST}")


def _create_app(data_dir: str, ca_bundle: str, shell: Shell, token: str | None) -> Flask:
    """The app with the functions of Android. Arguments and errors as in `start`."""
    if not Path(ca_bundle).is_file():
        raise ConfigError(f"CA bundle not found: {ca_bundle}")
    os.environ["SSL_CERT_FILE"] = ca_bundle
    settings = settings_from_mapping({"DB_PATH": str(Path(data_dir) / DB_NAME)}, access_token=token)
    settings = replace(
        settings,
        storage_types=("google_drive", "webdav"),
        language=supported_language(shell.language()),
        version=shell.version(),  # the Android app contains no package metadata
    )
    secret_store = ShellSecretStore(shell.vault)
    browser = partial(open_browser, shell)
    return create_app(settings, secrets=secret_store, alerts=shell.alerts, open_browser=browser)


def _alerts(app: Flask) -> Alerts:
    return cast(Alerts, app.extensions[ALERTS_KEY])


def _app(data_dir: str, ca_bundle: str, shell: Shell) -> Flask:
    """The app of the server, or a new one without a server."""
    with _lock:
        running = _state.get("server")
        return running.app if running else _create_app(data_dir, ca_bundle, shell, token=None)


def run_reminders(data_dir: str, ca_bundle: str, shell: Shell) -> None:
    """Handle the reminders that are due, without a server. Errors as in `start`.

    Args:
        data_dir: As for `start`.
        ca_bundle: As for `start`.
        shell: As for `start`.
    """
    _alerts(_app(data_dir, ca_bundle, shell)).run()


def synchronize(data_dir: str, ca_bundle: str, shell: Shell) -> bool:
    """Synchronize the sessions, without a server. Errors as in `start`.

    Args:
        data_dir: As for `start`.
        ca_bundle: As for `start`.
        shell: As for `start`.

    Returns:
        False if it failed and can succeed later without the user.
    """
    service = synchronizer(_app(data_dir, ca_bundle, shell))
    return not service.is_connected or service.run_and_wait(SYNC_SECONDS) or service.status()["needs_login"]


def has_storage(_data_dir: str, _ca_bundle: str, _shell: Shell) -> bool:
    """Whether changes in the app have to be synchronized. The parameters are the ones of `start` and not used.

    Returns:
        True if the server runs and a storage is connected.
    """
    with _lock:
        running = _state.get("server")
    return running is not None and synchronizer(running.app).is_connected


def start(data_dir: str, ca_bundle: str, shell: Shell) -> dict[str, int | str]:
    """Start the server. If it already runs, return its data.

    Args:
        data_dir: Private directory of the app for the database and the settings.
        ca_bundle: PEM file with CA certificates. Needed because httpx2 only searches Linux system paths.
        shell: The functions of Android.

    Returns:
        `port` and `token`; the token is required as cookie `responses.ACCESS_COOKIE` on every request.

    Raises:
        ConfigError: If the CA bundle is missing.
        MigrationError: If the database cannot be used.
    """
    with _lock:
        if running := _state.get("server"):
            return running.info()
        token = secrets.token_urlsafe(32)
        app = _create_app(data_dir, ca_bundle, shell, token)
        with _listen() as sock:  # the server works on a duplicate of the socket
            server = make_server(HOST, 0, app, threaded=True, fd=sock.fileno())
        thread = threading.Thread(target=server.serve_forever, name="jl-teacher", daemon=True)
        thread.start()
        _state["server"] = _Running(app, server, thread, token)
        logger.info("Server started on port %d", server.port)
        synchronizer(app).request()
        _alerts(app).plan()  # the system drops the alarms if the user stops the app
        return _state["server"].info()


def stop() -> None:
    """Stop the server, if it runs."""
    with _lock:
        if running := _state.pop("server", None):
            running.server.shutdown()
            running.thread.join()
            running.server.server_close()
            logger.info("Server stopped")
