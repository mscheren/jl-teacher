"""Entry point for the Android app: runs the web app in-process for the WebView (called from Kotlin via Chaquopy)."""

import logging
import os
import secrets
import socket
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from werkzeug.serving import BaseWSGIServer, make_server

from jl_teacher import create_app
from jl_teacher.config import ConfigError, settings_from_mapping

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
DB_NAME = "app.db"
# Fixed, because the WebView keeps the theme choice per address including the port
PREFERRED_PORT = 47814
SETTINGS_URL = "jl-teacher://settings"  # intercepted by MainActivity.kt


@dataclass(frozen=True)
class _Running:
    server: BaseWSGIServer
    thread: threading.Thread
    token: str

    def info(self) -> dict[str, int | str]:
        """What the shell needs to open the app."""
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


def start(
    api_key: str, data_dir: str, ca_bundle: str, options: Mapping[str, str] | None = None
) -> dict[str, int | str]:
    """Start the server. If it already runs, return its data; call `stop()` first to apply new values.

    Args:
        api_key: Gemini API key.
        data_dir: Private directory of the app for the database.
        ca_bundle: PEM file with CA certificates. Needed because httpx2 only searches Linux system paths.
        options: Further settings, keys as in .env.example.

    Returns:
        `port` and `token`; the token is required as cookie `common.ACCESS_COOKIE` on every request.

    Raises:
        ConfigError: If a value is invalid or the CA bundle is missing.
        MigrationError: If the database cannot be used.
    """
    with _lock:
        if running := _state.get("server"):
            return running.info()
        if not Path(ca_bundle).is_file():
            raise ConfigError(f"CA bundle not found: {ca_bundle}")
        os.environ["SSL_CERT_FILE"] = ca_bundle
        token = secrets.token_urlsafe(32)
        values = {**(options or {}), "GEMINI_API_KEY": api_key, "DB_PATH": str(Path(data_dir) / DB_NAME)}
        app = create_app(settings_from_mapping(values, access_token=token, settings_url=SETTINGS_URL))
        with _listen() as sock:  # the server works on a duplicate of the socket
            server = make_server(HOST, 0, app, threaded=True, fd=sock.fileno())
        thread = threading.Thread(target=server.serve_forever, name="jl-teacher", daemon=True)
        thread.start()
        _state["server"] = _Running(server, thread, token)
        logger.info("Server started on port %d", server.port)
        return _state["server"].info()


def stop() -> None:
    """Stop the server, if it runs."""
    with _lock:
        if running := _state.pop("server", None):
            running.server.shutdown()
            running.thread.join()
            running.server.server_close()
            logger.info("Server stopped")
