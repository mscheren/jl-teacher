"""HTTP client for the storages, and the repetition of failed requests."""

import logging
import random
import time
from collections.abc import Callable

import httpx2

from jl_teacher.catalogue import Text
from jl_teacher.storage.base import StorageError

logger = logging.getLogger(__name__)

TIMEOUT = httpx2.Timeout(60, connect=10)
USER_AGENT = "Japanese learning app (local use)"
ATTEMPTS = 5


def http_client() -> httpx2.Client:
    """A client that does not follow redirects, because these could lead to a server that must not get the login.

    Returns:
        The client.
    """
    return httpx2.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})


def wait(attempt: int) -> None:
    """Pause before the next attempt, longer every time. The random part spreads the requests of several devices.

    Args:
        attempt: The number of the failed attempt, starting with 0.
    """
    time.sleep(2**attempt + random.random())  # noqa: S311  # nosec B311


def send_repeatedly(
    send: Callable[[], httpx2.Response], is_temporary: Callable[[httpx2.Response], bool], unreachable: Text
) -> httpx2.Response:
    """Send a request, repeatedly if the connection breaks or the server is overloaded.

    Args:
        send: Sends the request once.
        is_temporary: True for an answer after which the same request can succeed later.
        unreachable: Text for users if there is no answer.

    Returns:
        The last response, which can still have an error status.

    Raises:
        StorageError: If there is no answer.
        AssertionError: Only after a mistake in the code.
    """
    for attempt in range(ATTEMPTS):
        is_last = attempt == ATTEMPTS - 1
        try:
            response = send()
        except httpx2.HTTPError as exc:
            logger.warning("Request to the storage failed: %s", exc)
            if is_last or isinstance(exc, (httpx2.ConnectError, httpx2.ConnectTimeout)):
                raise StorageError(unreachable) from exc
        else:
            if is_last or not is_temporary(response):
                return response
        wait(attempt)
    raise AssertionError("The last attempt returns or raises")
