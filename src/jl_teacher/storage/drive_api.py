"""Requests to the Google Drive API with login, repetition and messages for users."""

import logging
import random
import time
from typing import Any

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.storage.base import LoginError, StorageError
from jl_teacher.storage.oauth import LOGIN_AGAIN, NOT_REACHABLE, AccessTokens

logger = logging.getLogger(__name__)

API_URL = "https://www.googleapis.com/drive/v3"
ATTEMPTS = 5
RATE_LIMITS = {"rateLimitExceeded", "userRateLimitExceeded"}
MESSAGES = {
    "accessNotConfigured": "The Google Drive API is not activated in the Google Cloud project of the client.",
    "SERVICE_DISABLED": "The Google Drive API is not activated in the Google Cloud project of the client.",
    "storageQuotaExceeded": "The storage of Google Drive is full.",
    "domainPolicy": "The administrator of the Google account does not allow apps for Google Drive.",
}
NO_PERMISSION = {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}


class _Reason(BaseModel):
    reason: str = ""


class _Details(BaseModel):
    errors: list[_Reason] = []
    details: list[_Reason] = []


class _ErrorAnswer(BaseModel):
    error: _Details = _Details()


class _User(BaseModel):
    permissionId: str  # noqa: N815  # pylint: disable=invalid-name  # name in the API
    emailAddress: str  # noqa: N815  # pylint: disable=invalid-name


class _About(BaseModel):
    user: _User


def _reasons(response: httpx2.Response) -> set[str]:
    try:
        error = _ErrorAnswer.model_validate_json(response.content).error
    except ValidationError:
        return set()
    return {item.reason for item in (*error.errors, *error.details) if item.reason}


def wait(attempt: int) -> None:
    """Pause before the next attempt, longer every time. The random part spreads the requests of several devices."""
    time.sleep(2**attempt + random.random())  # noqa: S311  # nosec B311


class DriveApi:
    """Sends requests for one account."""

    def __init__(self, client: httpx2.Client, tokens: AccessTokens):
        self._client = client
        self._tokens = tokens

    def send(self, method: str, url: str, headers: dict[str, str] | None = None, **values: Any) -> httpx2.Response:
        """Send a request once, a second time with a new access token if the first one is rejected.

        Raises:
            httpx2.HTTPError: If Google is not reachable.
            LoginError: If the user has to sign in again.
        """
        for _ in range(2):
            login = {"Authorization": f"Bearer {self._tokens.current()}"}
            response = self._client.request(method, url, headers={**(headers or {}), **login}, **values)
            if response.status_code != 401:
                return response
            self._tokens.drop()
        raise LoginError(LOGIN_AGAIN)

    @staticmethod
    def is_temporary(response: httpx2.Response) -> bool:
        """True if the same request can succeed later."""
        status = response.status_code
        return status == 429 or status >= 500 or (status == 403 and bool(_reasons(response) & RATE_LIMITS))

    def request(self, method: str, url: str, expected: tuple[int, ...] = (), **values: Any) -> httpx2.Response:
        """Send a request, repeatedly if the connection breaks or Google is overloaded.

        Args:
            method: HTTP method.
            url: Address.
            expected: Status codes that are no errors, in addition to the successful ones.
            values: Other parameters of `httpx2.Client.request`.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        for attempt in range(ATTEMPTS):
            is_last = attempt == ATTEMPTS - 1
            try:
                response = self.send(method, url, **values)
            except httpx2.HTTPError as exc:
                logger.warning("Google Drive request failed: %s", exc)
                if is_last or isinstance(exc, (httpx2.ConnectError, httpx2.ConnectTimeout)):
                    raise StorageError(NOT_REACHABLE) from exc
            else:
                if is_last or not self.is_temporary(response):
                    break
            wait(attempt)
        if response.is_success or response.status_code in expected:
            return response
        raise self._error(response)

    @staticmethod
    def _error(response: httpx2.Response) -> StorageError:
        reasons = _reasons(response)
        logger.warning("Google Drive answered with %d: %s", response.status_code, ", ".join(sorted(reasons)))
        if reasons & NO_PERMISSION:
            return LoginError(LOGIN_AGAIN)
        for reason, message in MESSAGES.items():
            if reason in reasons:
                return StorageError(message)
        return StorageError(f"Google Drive returned an error ({response.status_code}).")

    def account(self) -> tuple[str, str]:
        """Id and email address of the account. Raises like `request`."""
        response = self.request("GET", f"{API_URL}/about", params={"fields": "user(permissionId,emailAddress)"})
        try:
            user = _About.model_validate_json(response.content).user
        except ValidationError as exc:
            raise StorageError("Google Drive returned an unexpected answer.") from exc
        return user.permissionId, user.emailAddress
