"""Google login with an OAuth client of type Desktop: authorization code with PKCE and access tokens.

https://developers.google.com/identity/protocols/oauth2/native-app
"""

import base64
import hashlib
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.storage import http
from jl_teacher.storage.base import LoginError, StorageError

logger = logging.getLogger(__name__)

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105  # nosec B105  # an address
SCOPE = "https://www.googleapis.com/auth/drive.file"  # only files that the app created
EXPIRY_MARGIN = 60  # seconds
LOGIN_AGAIN = Text("drive.login_expired")
CLIENT_REJECTED = Text("drive.client_rejected")
NOT_REACHABLE = Text("drive.not_reachable")


def client_secret_name(client_id: str) -> str:
    """Name of the client secret in the secret store.

    Args:
        client_id: Of the OAuth client.

    Returns:
        The name for the secret store.
    """
    return f"google_client_secret@{client_id}"


def refresh_token_name(client_id: str) -> str:
    """Name of the refresh token in the secret store.

    Args:
        client_id: Of the OAuth client.

    Returns:
        The name for the secret store.
    """
    return f"google_refresh_token@{client_id}"


class Token(BaseModel):
    """The answer of the token endpoint."""

    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: str = Field(repr=False)
    expires_in: int
    refresh_token: str | None = Field(default=None, repr=False)
    scope: str = ""


class _TokenError(BaseModel):
    error: str = ""


@dataclass(frozen=True)
class Attempt:
    """A login that was started. `state` and `verifier` prove that the answer belongs to it."""

    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str
    state: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(64), repr=False)

    @property
    def url(self) -> str:
        """The page of Google on which the user agrees."""
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b"=")
        parameters = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "state": self.state,
            "code_challenge": challenge.decode(),
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent select_account",  # otherwise a repeated login can return no refresh token
        }
        return f"{AUTHORIZATION_URL}?{urlencode(parameters)}"


def _request_token(client: httpx2.Client, values: dict[str, str]) -> Token:
    """Send a request to the token endpoint.

    Raises:
        LoginError: If Google rejects the login or the client.
        StorageError: If Google is not reachable or answers unexpectedly.
    """
    try:
        response = client.post(TOKEN_URL, data=values)
        if response.is_success:
            return Token.model_validate_json(response.content)
        reason = _TokenError.model_validate_json(response.content).error
    except httpx2.HTTPError as exc:
        logger.warning("Token request failed: %s", exc)
        raise StorageError(NOT_REACHABLE) from exc
    except ValidationError as exc:
        logger.warning("Unexpected answer to a token request: %s", exc)
        raise StorageError(Text("drive.login_unexpected")) from exc
    logger.warning("Token request rejected: %s %s", response.status_code, reason)
    if reason == "invalid_grant":
        raise LoginError(LOGIN_AGAIN)
    if reason in ("invalid_client", "unauthorized_client", "deleted_client"):
        raise LoginError(CLIENT_REJECTED)
    raise StorageError(Text("drive.login_error", status=response.status_code))


def exchange_code(attempt: Attempt, code: str) -> Token:
    """Get the tokens for the code from the redirect.

    Args:
        attempt: The login that the code belongs to.
        code: From the answer of Google.

    Returns:
        The tokens.

    Raises:
        LoginError: If Google rejects the code or the client, or if a permission is missing.
        StorageError: If Google is not reachable or answers with another error.
    """
    with http.http_client() as client:
        token = _request_token(
            client,
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": attempt.client_id,
                "client_secret": attempt.client_secret,
                "code_verifier": attempt.verifier,
                "redirect_uri": attempt.redirect_uri,
            },
        )
    if SCOPE not in token.scope.split() or not token.refresh_token:
        raise LoginError(Text("drive.no_permission"))
    return token


class AccessTokens:
    """Creates access tokens from the stored refresh token. They are only kept in memory."""

    def __init__(self, client: httpx2.Client, client_id: str, get_secret: Callable[[str], str | None]):
        self._client = client
        self._client_id = client_id
        self._get_secret = get_secret
        self._current: tuple[str, float] | None = None  # with the end of its validity

    def current(self) -> str:
        """An access token that has not expired.

        Returns:
            The token.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If Google is not reachable.
        """
        if self._current and time.monotonic() < self._current[1]:
            return self._current[0]
        try:
            secret = self._get_secret(client_secret_name(self._client_id))
            refresh_token = self._get_secret(refresh_token_name(self._client_id))
        except StoreError as exc:
            raise StorageError(exc.text) from exc
        if not secret or not refresh_token:
            raise LoginError(LOGIN_AGAIN)
        started = time.monotonic()
        token = _request_token(
            self._client,
            {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": self._client_id,
                "client_secret": secret,
            },
        )
        self._current = token.access_token, started + token.expires_in - EXPIRY_MARGIN
        return token.access_token

    def drop(self) -> None:
        """Do not use the current token anymore, because it was rejected."""
        self._current = None
