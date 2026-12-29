"""The functions of the Android app that Python uses. The Kotlin objects (Shell.kt) are passed in by mobile.py."""

import logging
from collections.abc import Callable
from typing import Protocol, TypeVar

from jl_teacher.alerts import AlertPlatform
from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.storage.base import StorageError

logger = logging.getLogger(__name__)

T = TypeVar("T")


class Vault(Protocol):
    """Storage for secrets, encrypted with the Android Keystore (SecretVault.kt)."""

    def get(self, name: str) -> str | None:
        """Read a secret.

        Args:
            name: The name of the secret.

        Returns:
            The value, None if it is not set or can no longer be decrypted.
        """

    def set(self, name: str, value: str) -> None:
        """Store the secret.

        Args:
            name: The name of the secret.
            value: The value.
        """

    def delete(self, name: str) -> None:
        """Remove the secret, if it is set.

        Args:
            name: The name of the secret.
        """


class Shell(Protocol):
    """The functions of Android (Shell.kt)."""

    @property
    def vault(self) -> Vault:
        """The storage for secrets."""

    @property
    def alerts(self) -> AlertPlatform:
        """Alarms and notifications."""

    def language(self) -> str:
        """The language of the phone as a code, for example "de"."""

    def version(self) -> str:
        """The version of the installed app, for example "1.2.3"."""

    def browse(self, url: str) -> None:
        """Open the login page of Google in the browser of the phone.

        Args:
            url: The address of the page.
        """


class ShellSecretStore:
    """SecretStore in the vault."""

    def __init__(self, vault: Vault):
        self._vault = vault

    def _call(self, function: Callable[[], T]) -> T:
        try:
            return function()
        except Exception as exc:  # pylint: disable=broad-exception-caught  # Java exceptions have no common Python type
            logger.error("The Android Keystore failed: %s", exc)
            raise StoreError(Text("phone.no_secure_storage")) from exc

    def get(self, name: str) -> str | None:
        """Read a secret, see `SecretStore.get`.

        Args:
            name: The name of the secret.

        Returns:
            The value, None if it is not set.

        Raises:
            StoreError: If the Keystore of the phone fails.
        """
        return self._call(lambda: self._vault.get(name))

    def set(self, name: str, value: str) -> None:
        """Store a secret, see `SecretStore.set`.

        Args:
            name: The name of the secret.
            value: The value.

        Raises:
            StoreError: If the Keystore of the phone fails.
        """
        self._call(lambda: self._vault.set(name, value))

    def delete(self, name: str) -> None:
        """Remove a secret, see `SecretStore.delete`.

        Args:
            name: The name of the secret.

        Raises:
            StoreError: If the Keystore of the phone fails.
        """
        self._call(lambda: self._vault.delete(name))

    def discard(self) -> None:
        """See SecretStore. The vault leaves out what it cannot decrypt, so it is always usable."""


def open_browser(shell: Shell, url: str) -> None:
    """Open a login page in the browser.

    Args:
        shell: The shell of the Android app.
        url: The address of the page.

    Raises:
        StorageError: If the browser cannot be opened.
    """
    try:
        shell.browse(url)
    except Exception as exc:  # pylint: disable=broad-exception-caught  # see ShellSecretStore
        logger.error("The browser could not be opened: %s", type(exc).__name__)  # the message can contain the address
        raise StorageError(Text("phone.no_browser")) from None
