"""Requests to the Google Drive API with login, repetition and messages for users."""

import logging
from typing import Any

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.storage.base import LoginError, StorageError
from jl_teacher.storage.http import send_repeatedly
from jl_teacher.storage.oauth import LOGIN_AGAIN, NOT_REACHABLE, AccessTokens

logger = logging.getLogger(__name__)

API_URL = "https://www.googleapis.com/drive/v3"
RATE_LIMITS = {"rateLimitExceeded", "userRateLimitExceeded"}
MESSAGES = {
    "accessNotConfigured": Text("drive.not_activated"),
    "SERVICE_DISABLED": Text("drive.not_activated"),
    "storageQuotaExceeded": Text("drive.full"),
    "domainPolicy": Text("drive.policy"),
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


class DriveApi:
    """Sends requests for one account."""

    def __init__(self, client: httpx2.Client, tokens: AccessTokens):
        self._client = client
        self._tokens = tokens

    def send(self, method: str, url: str, headers: dict[str, str] | None = None, **values: Any) -> httpx2.Response:
        """Send a request once, a second time with a new access token if the first one is rejected.

        Args:
            method: HTTP method.
            url: Address.
            headers: Additional headers.
            **values: Other parameters of `httpx2.Client.request`.

        Returns:
            The response, also one with an error status other than 401.

        Raises:
            httpx2.HTTPError: If Google is not reachable.
            LoginError: If the user has to sign in again.
            StorageError: If there is no access token for another reason.
        """
        for _ in range(2):
            login = {"Authorization": f"Bearer {self._tokens.current()}"}
            response = self._client.request(method, url, headers={**(headers or {}), **login}, **values)
            if response.status_code != 401:
                return response
            self._tokens.drop()
        raise LoginError(LOGIN_AGAIN)

    @staticmethod
    def _is_temporary(response: httpx2.Response) -> bool:
        status = response.status_code
        return status == 429 or status >= 500 or (status == 403 and bool(_reasons(response) & RATE_LIMITS))

    def request(self, method: str, url: str, expected: tuple[int, ...] = (), **values: Any) -> httpx2.Response:
        """Send a request, see `send_repeatedly`.

        Args:
            method: HTTP method.
            url: Address.
            expected: Status codes that are no errors, in addition to the successful ones.
            **values: Other parameters of `httpx2.Client.request`.

        Returns:
            The successful or expected response.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        response = send_repeatedly(lambda: self.send(method, url, **values), self._is_temporary, NOT_REACHABLE)
        if response.is_success or response.status_code in expected:
            return response
        raise self._error(response)

    @staticmethod
    def _error(response: httpx2.Response) -> StorageError:
        reasons = _reasons(response)
        logger.warning("Google Drive answered with %d: %s", response.status_code, ", ".join(sorted(reasons)))
        if reasons & NO_PERMISSION:
            return LoginError(LOGIN_AGAIN)
        for reason, text in MESSAGES.items():
            if reason in reasons:
                return StorageError(text)
        return StorageError(Text("drive.error", status=response.status_code))

    def account(self) -> tuple[str, str]:
        """The account of the user.

        Returns:
            Its id and email address.

        Raises:
            LoginError: If the user has to sign in again.
            StorageError: If the request fails.
        """
        response = self.request("GET", f"{API_URL}/about", params={"fields": "user(permissionId,emailAddress)"})
        try:
            user = _About.model_validate_json(response.content).user
        except ValidationError as exc:
            raise StorageError(Text("drive.unexpected")) from exc
        return user.permissionId, user.emailAddress
