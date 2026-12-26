"""API keys and other secrets from the UI, separate from the settings, the database and the export."""

import threading
from pathlib import Path
from typing import Protocol

from pydantic import ConfigDict, TypeAdapter, ValidationError

from jl_teacher.files import StoreError, read_private, write_private

FILE_NAME = "secrets.json"
LLM_API_KEY = "llm_api_key"

# without the option, the messages of pydantic and therefore the logs contain the secrets
_SECRETS = TypeAdapter(dict[str, str], config=ConfigDict(hide_input_in_errors=True))


class SecretStore(Protocol):
    """Secrets by name. Every method raises StoreError if the store is not usable."""

    def get(self, name: str) -> str | None:
        """The secret, None if it is not set."""

    def set(self, name: str, value: str) -> None:
        """Store the secret, replacing the previous one."""

    def delete(self, name: str) -> None:
        """Remove the secret, if it is set."""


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
            raise StoreError(f"The keys in {self._path} are damaged.") from exc

    def _save(self, secrets: dict[str, str]) -> None:
        write_private(self._path, _SECRETS.dump_json(secrets, indent=2))

    def get(self, name: str) -> str | None:
        """See SecretStore."""
        return self._load().get(name)

    def set(self, name: str, value: str) -> None:
        """See SecretStore."""
        with self._lock:
            self._save({**self._load(), name: value})

    def delete(self, name: str) -> None:
        """See SecretStore."""
        with self._lock:
            secrets = self._load()
            if secrets.pop(name, None) is not None:
                self._save(secrets)
