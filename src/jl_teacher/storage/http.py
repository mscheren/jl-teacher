"""HTTP client for the storages."""

import httpx2

TIMEOUT = httpx2.Timeout(60, connect=10)
USER_AGENT = "Japanese learning app (local use)"


def http_client() -> httpx2.Client:
    """A client that does not follow redirects, because these could lead to a server that must not get the login."""
    return httpx2.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
