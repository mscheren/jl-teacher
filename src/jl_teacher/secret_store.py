"""API keys and other secrets from the UI, separate from the settings, the database and the export."""

import threading
from pathlib import Path
from typing import Protocol

from pydantic import ConfigDict, TypeAdapter, ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError, read_private, set_aside, write_private
from jl_teacher.urls import host

FILE_NAME = "secrets.json"

# without the option, the messages of pydantic and therefore the logs contain the secrets
_SECRETS = TypeAdapter(dict[str, str], config=ConfigDict(hide_input_in_errors=True))


def llm_key_name(base_url: str) -> str:
    """Name of the API key for an endpoint. It contains the host, so a key is never sent to another server.

    Args:
        base_url: The address of the API.

    Returns:
        The name for the secret store.
    """
    return f"llm_api_key@{host(base_url)}"


class SecretStore(Protocol):
    """Secrets by name. Every method raises StoreError if the store is not usable."""

    def get(self, name: str) -> str | None:
        """Read a secret.

        Args:
            name: The name of the secret.

        Returns:
            The value, None if it is not set.

        Raises:
            StoreError: If the store is not usable.
        """

    def set(self, name: str, value: str) -> None:
        """Store the secret, replacing the previous one.

        Args:
            name: The name of the secret.
            value: The value.

        Raises:
            StoreError: If the store is not usable.
        """

    def delete(self, name: str) -> None:
        """Remove the secret, if it is set.

        Args:
            name: The name of the secret.

        Raises:
            StoreError: If the store is not usable.
        """

    def discard(self) -> None:
        """Start with an empty store if the present one is not usable."""


class FileSecretStore:
    """Secrets in a JSON file that only the owner can read (on Windows everyone with access to the folder)."""

    def __init__(self, folder: Path):
        self._path = folder / FILE_NAME
        self._lock = threading.Lock()

    def _load(self) -> dict[str, str]:
        content = read_private(self._path)
        if content is None:
            return {}
        try:
            return _SECRETS.validate_json(content)
        except ValidationError as exc:
            raise StoreError(Text("file.keys_damaged", path=self._path)) from exc

    def _save(self, secrets: dict[str, str]) -> None:
        write_private(self._path, _SECRETS.dump_json(secrets, indent=2))

    def get(self, name: str) -> str | None:
        """Read a secret, see `SecretStore.get`.

        Args:
            name: The name of the secret.

        Returns:
            The value, None if it is not set.

        Raises:
            StoreError: If the store is not usable.
        """
        return self._load().get(name)

    def set(self, name: str, value: str) -> None:
        """Store a secret, see `SecretStore.set`.

        Args:
            name: The name of the secret.
            value: The value.

        Raises:
            StoreError: If the store is not usable.
        """
        with self._lock:
            self._save({**self._load(), name: value})

    def delete(self, name: str) -> None:
        """Remove a secret, see `SecretStore.delete`.

        Args:
            name: The name of the secret.

        Raises:
            StoreError: If the store is not usable.
        """
        with self._lock:
            secrets = self._load()
            if secrets.pop(name, None) is not None:
                self._save(secrets)

    def discard(self) -> None:
        """See SecretStore. The unusable file is set aside."""
        with self._lock:
            try:
                self._load()
            except StoreError:
                set_aside(self._path)
