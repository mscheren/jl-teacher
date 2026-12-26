"""The functions of the Android app that Python uses. The Kotlin objects (Shell.kt) are passed in by mobile.py."""

import logging
from collections.abc import Callable
from typing import Protocol, TypeVar

from jl_teacher.alerts import AlertPlatform
from jl_teacher.config import DEFAULT_BASE_URL, REASONING_EFFORTS, Settings
from jl_teacher.files import StoreError
from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.settings_store import FunctionSettings, LLMSettings, SettingsStore
from jl_teacher.storage.base import StorageError

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Names in the preferences of version 1.0
OLD_KEY = "api_key"
OLD_MODEL = "model"  # for all functions, empty for the default
OLD_EFFORT = "effort"  # for the image recognition, or OLD_NO_EFFORT for all functions
OLD_NO_EFFORT = "off"


class Vault(Protocol):
    """Storage for secrets, encrypted with the Android Keystore (SecretVault.kt)."""

    def get(self, name: str) -> str | None:
        """The secret, None if it is not set or can no longer be decrypted."""

    def set(self, name: str, value: str) -> None:
        """Store the secret."""

    def delete(self, name: str) -> None:
        """Remove the value, also one that is not encrypted."""


class Shell(Protocol):
    """The functions of Android (Shell.kt)."""

    @property
    def vault(self) -> Vault:
        """The storage for secrets."""

    @property
    def alerts(self) -> AlertPlatform:
        """Alarms and notifications."""

    def old(self, name: str) -> str | None:
        """A setting that version 1.0 stored without encryption."""

    def browse(self, url: str) -> None:
        """Open the login page of Google in the browser of the phone."""


class ShellSecretStore:
    """SecretStore in the vault."""

    def __init__(self, vault: Vault):
        self._vault = vault

    def _call(self, function: Callable[[], T]) -> T:
        try:
            return function()
        except Exception as exc:  # pylint: disable=broad-exception-caught  # Java exceptions have no common Python type
            logger.error("The Android Keystore failed: %s", exc)
            raise StoreError("The secure storage of the phone cannot be used.") from exc

    def get(self, name: str) -> str | None:
        """See SecretStore."""
        return self._call(lambda: self._vault.get(name))

    def set(self, name: str, value: str) -> None:
        """See SecretStore."""
        self._call(lambda: self._vault.set(name, value))

    def delete(self, name: str) -> None:
        """See SecretStore."""
        self._call(lambda: self._vault.delete(name))

    def discard(self) -> None:
        """See SecretStore. The vault leaves out what it cannot decrypt, so it is always usable."""


def open_browser(shell: Shell, url: str) -> None:
    """Open a login page in the browser. Raises StorageError if this fails."""
    try:
        shell.browse(url)
    except Exception as exc:  # pylint: disable=broad-exception-caught  # see ShellSecretStore
        logger.error("The browser could not be opened: %s", type(exc).__name__)  # the message can contain the address
        raise StorageError("The browser of the phone could not be opened.") from None


def _old_settings(shell: Shell) -> LLMSettings:
    """The model and the effort of version 1.0. The defaults are not stored, so that they can change."""
    effort = shell.old(OLD_EFFORT)
    values: dict[str, FunctionSettings] = {}
    if effort == OLD_NO_EFFORT:
        values = {name: FunctionSettings(effort="") for name in LLMSettings().functions()}
    elif effort in REASONING_EFFORTS and effort != Settings.reasoning_effort_recognition:
        values = {"recognition": FunctionSettings.model_validate({"effort": effort})}
    return LLMSettings.model_validate({"model": (shell.old(OLD_MODEL) or "").strip() or None, **values})


def take_over_settings(shell: Shell, store: SettingsStore, secrets: SecretStore) -> None:
    """Move the settings of version 1.0 to the present stores, once. Values that are already there are kept.

    The old values are deleted after the new ones were read back. If something fails, they stay for the next start,
    also a key that cannot be decrypted now.
    """
    if all(shell.old(name) is None for name in (OLD_KEY, OLD_MODEL, OLD_EFFORT)):
        return
    key_name = llm_key_name(DEFAULT_BASE_URL)
    try:
        key = secrets.get(OLD_KEY)
        old = _old_settings(shell)
        if key and not secrets.get(key_name):
            secrets.set(key_name, key)
        stored = store.load()
        if old != LLMSettings() and "gemini" not in stored.providers:
            stored = stored.model_copy(update={"providers": {**stored.providers, "gemini": old}})
            store.save(stored)
        if (key and not secrets.get(key_name)) or store.load() != stored:
            raise StoreError("The stored values differ from the old ones.")
        for name in (OLD_MODEL, OLD_EFFORT, *([OLD_KEY] if key else [])):
            secrets.delete(name)
        logger.info("Settings of version 1.0 taken over")
    except (StoreError, ValueError) as exc:  # ValueError: a model name that is not valid
        logger.error("The settings of version 1.0 could not be taken over: %s", exc)
