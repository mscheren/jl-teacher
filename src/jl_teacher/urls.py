"""Helpers for the addresses of services."""

import ipaddress
from urllib.parse import quote, urlsplit

from jl_teacher.catalogue import InvalidValueError, Text

GEMINI_HOST = "generativelanguage.googleapis.com"
COMPLETIONS_PATH = "chat/completions"
TRANSCRIPTIONS_PATH = "audio/transcriptions"
LOCAL_SUFFIXES = (".local", ".localhost")


def host(url: str) -> str:
    """The host of an address. API keys are bound to it.

    Args:
        url: The address.

    Returns:
        The host in lower case with its port, for example `localhost:8080`.
    """
    return urlsplit(url).netloc.lower()


def is_private(name: str) -> bool:
    """Whether a host belongs to this computer or to the local network.

    Args:
        name: The host name or IP address.

    Returns:
        True for private addresses, names without a dot and local names.
    """
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return "." not in name or name.endswith(LOCAL_SUFFIXES)
    return address.is_private and not address.is_unspecified


def _check(url: str, not_encrypted: Text) -> None:
    """Raise InvalidValueError if a secret must not be sent to an address, for http:// with the text `not_encrypted`."""
    if "{" in url or "}" in url:
        raise InvalidValueError(Text("address.placeholder"))
    try:
        parts = urlsplit(url)
        name, _ = parts.hostname, parts.port  # reading the port checks it
    except ValueError:
        name = None
    if not name or parts.scheme not in ("https", "http") or any(char.isspace() for char in url):
        raise InvalidValueError(Text("address.invalid"))
    if parts.username is not None or parts.query or parts.fragment:
        raise InvalidValueError(Text("address.extra_parts"))
    if parts.scheme == "http" and not is_private(name):
        raise InvalidValueError(not_encrypted)


def normalized_base_url(value: str) -> str:
    """Check the address of an API that a user entered, and remove the path of a function from its end.

    Args:
        value: The address as entered.

    Returns:
        The address with one slash at the end.

    Raises:
        InvalidValueError: If the address is not valid or a key must not be sent to it.
    """
    url = value.strip().rstrip("/")
    for path in (COMPLETIONS_PATH, TRANSCRIPTIONS_PATH):
        url = url.removesuffix(f"/{path}").rstrip("/")
    _check(url, Text("address.key_not_encrypted"))
    return f"{url}/"


def normalized_folder_url(value: str) -> str:
    """Check the address of a folder that a user entered, and encode spaces and other characters in its path.

    Args:
        value: The address as entered.

    Returns:
        The address with one slash at the end.

    Raises:
        InvalidValueError: If the address is not valid or a password must not be sent to it.
    """
    url = quote(value.strip().rstrip("/"), safe="%/:@[]?#{}!$&'()*+,;=~")
    _check(url, Text("address.password_not_encrypted"))
    return f"{url}/"
