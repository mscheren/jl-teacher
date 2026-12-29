"""The login at Google Drive, from the entered client to the account."""

import hmac
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from jl_teacher.catalogue import Text
from jl_teacher.storage import http
from jl_teacher.storage.base import StorageError
from jl_teacher.storage.connection import DriveConnection
from jl_teacher.storage.drive_api import DriveApi
from jl_teacher.storage.oauth import AccessTokens, Attempt, client_secret_name, exchange_code, refresh_token_name

logger = logging.getLogger(__name__)

LOGIN_SECONDS = 600.0
CANCELLED = Text("drive.login_cancelled")
INVALID_LOGIN = Text("drive.invalid_login")


class UnknownLogin(Exception):
    """The answer does not belong to the last login that was started, or it is too late."""


@dataclass(frozen=True)
class DriveLogin:
    """A successful login that can be connected."""

    connection: DriveConnection
    secrets: dict[str, str] = field(repr=False)  # by name in the secret store


class DriveLogins:
    """At most one login at a time. Nothing is stored before the user connects the storage."""

    def __init__(self, open_browser: Callable[[str], None] | None = None) -> None:
        """`open_browser` opens the login page outside of the app."""
        self._open_browser = open_browser
        self._lock = threading.Lock()
        self._attempt: tuple[Attempt, str, float] | None = None  # with the page and the end of its validity
        self._answer: tuple[Attempt, str, float] | None = None  # with the code and the end of its validity
        self._completing: Attempt | None = None  # None as well if its result is not wanted anymore
        self._done: DriveLogin | None = None
        self._error: Text | None = None

    def begin(self, client_id: str, client_secret: str, redirect_uri: str, page: str) -> str:
        """Start a login, instead of an earlier one.

        Args:
            client_id: Of the OAuth client.
            client_secret: Of the OAuth client.
            redirect_uri: To which Google sends the answer.
            page: To which the user returns at the end.

        Returns:
            The address for the browser.

        Raises:
            StorageError: If the browser cannot be opened.
        """
        attempt = Attempt(client_id, client_secret, redirect_uri)
        with self._lock:
            self._attempt = attempt, page, time.monotonic() + LOGIN_SECONDS
            self._answer = self._completing = self._done = self._error = None
        if self._open_browser:
            try:
                self._open_browser(attempt.url)
            except StorageError:
                self.forget()
                raise
        return attempt.url

    def accept(self, state: str, code: str | None) -> str:
        """Take over the answer of Google for `complete`. Without a code, `error` contains the reason.

        Args:
            state: From the answer. It is only valid once.
            code: From the answer, None if the user did not agree.

        Returns:
            The page to which the user returns.

        Raises:
            UnknownLogin: If the state does not belong to the current login, or if the login took too long.
        """
        with self._lock:
            if self._attempt is None or not hmac.compare_digest(self._attempt[0].state.encode(), state.encode()):
                raise UnknownLogin
            (attempt, page, deadline), self._attempt = self._attempt, None
            if time.monotonic() > deadline:
                raise UnknownLogin
            if code:
                self._answer = attempt, code, deadline
            else:
                self._error = CANCELLED
        return page

    def complete(self) -> DriveLogin | None:
        """Get the account for the accepted answer. If this fails, `error` contains the reason.

        Returns:
            The login, None if it failed, was dropped in the meantime, or if there is no accepted answer.
        """
        with self._lock:
            if self._answer is None:
                return None
            (attempt, code, deadline), self._answer = self._answer, None
            if time.monotonic() > deadline:
                self._error = INVALID_LOGIN
                return None
            self._completing = attempt
        done: DriveLogin | None = None
        error: Text | None = None
        try:
            done = self._log_in(attempt, code)
        except StorageError as exc:
            error = exc.text
        with self._lock:
            if self._completing is not attempt:
                return None
            self._completing = None
            self._done, self._error = done, error
        return done

    @staticmethod
    def _log_in(attempt: Attempt, code: str) -> DriveLogin:
        token = exchange_code(attempt, code)
        client_id = attempt.client_id
        secrets = {
            client_secret_name(client_id): attempt.client_secret,
            refresh_token_name(client_id): token.refresh_token or "",
        }
        with http.http_client() as client:
            account_id, email = DriveApi(client, AccessTokens(client, client_id, secrets.get)).account()
        logger.info("Login at Google Drive finished")
        connection = DriveConnection(type="google_drive", client_id=client_id, account_id=account_id, email=email)
        return DriveLogin(connection, secrets)

    @property
    def is_external(self) -> bool:
        """True if the login takes place outside of the app."""
        return self._open_browser is not None

    @property
    def is_waiting(self) -> bool:
        """True from the start of a login until its result or its time limit."""
        with self._lock:
            pending = self._attempt or self._answer
            return self._completing is not None or (pending is not None and time.monotonic() <= pending[2])

    @property
    def is_answered(self) -> bool:
        """True if `complete` has to be called, also after the time limit."""
        with self._lock:
            return self._answer is not None

    @property
    def done(self) -> DriveLogin | None:
        """The finished login that is not connected yet."""
        with self._lock:
            return self._done

    @property
    def error(self) -> Text | None:
        """Why the last login failed, for users."""
        with self._lock:
            return self._error

    def forget(self, error: Text | None = None) -> None:
        """Drop the login, for example because the storage is connected.

        Args:
            error: The reason, shown to the user.
        """
        with self._lock:
            self._attempt = self._answer = self._completing = self._done = None
            self._error = error
