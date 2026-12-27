"""Helpers for the addresses of services."""

import ipaddress
from urllib.parse import quote, urlsplit

GEMINI_HOST = "generativelanguage.googleapis.com"
COMPLETIONS_PATH = "chat/completions"
TRANSCRIPTIONS_PATH = "audio/transcriptions"
LOCAL_SUFFIXES = (".local", ".localhost")


def host(url: str) -> str:
    """The host of an address with its port, for example `localhost:8080`. API keys are bound to it."""
    return urlsplit(url).netloc.lower()


def is_private(name: str) -> bool:
    """True for a host name or IP address of this computer or of the local network."""
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return "." not in name or name.endswith(LOCAL_SUFFIXES)
    return address.is_private and not address.is_unspecified


def _check(url: str, secret: str) -> None:
    """Raise a ValueError with a message for users if a secret ("key" or "password") must not be sent to an address."""
    if "{" in url or "}" in url:
        raise ValueError("Please replace the part in braces.")
    try:
        parts = urlsplit(url)
        name, _ = parts.hostname, parts.port  # reading the port checks it
    except ValueError:
        name = None
    if not name or parts.scheme not in ("https", "http") or any(char.isspace() for char in url):
        raise ValueError("Please enter an address that starts with https://.")
    if parts.username is not None or parts.query or parts.fragment:
        raise ValueError("Please enter the address without a user name, ? and #.")
    if parts.scheme == "http" and not is_private(name):
        raise ValueError(f"http:// is only possible in the local network, because the {secret} is not encrypted.")


def normalized_base_url(value: str) -> str:
    """Check the address of an API that a user entered, and remove the path of a function from its end.

    Raises:
        ValueError: If a key must not be sent to this address. The message is for users.
    """
    url = value.strip().rstrip("/")
    for path in (COMPLETIONS_PATH, TRANSCRIPTIONS_PATH):
        url = url.removesuffix(f"/{path}").rstrip("/")
    _check(url, "key")
    return f"{url}/"


def normalized_folder_url(value: str) -> str:
    """Check the address of a folder that a user entered, and encode spaces and other characters in its path.

    Raises:
        ValueError: If a password must not be sent to this address. The message is for users.
    """
    url = quote(value.strip().rstrip("/"), safe="%/:@[]?#{}!$&'()*+,;=~")
    _check(url, "password")
    return f"{url}/"
