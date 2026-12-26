"""Helpers for the addresses of services."""

from urllib.parse import urlsplit

GEMINI_HOST = "generativelanguage.googleapis.com"


def host(url: str) -> str:
    """The host of an address with its port, for example `localhost:8080`. API keys are bound to it."""
    return urlsplit(url).netloc.lower()
