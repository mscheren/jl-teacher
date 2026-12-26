"""Settings from the UI, stored as JSON next to the database. Secrets are kept separately, see secret_store.py."""

import logging
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from jl_teacher.files import StoreError, read_private, set_aside, write_private

logger = logging.getLogger(__name__)

FILE_NAME = "settings.json"
FORMAT_VERSION = 1  # increase it with every change of the models below, because unknown fields are rejected

Effort = Literal["low", "medium", "high"]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FunctionSettings(_Section):
    """Model and reasoning effort of one function. None: not set in the UI."""

    model: ModelName | None = None
    effort: Literal["", Effort] | None = None  # empty: the parameter is not sent


class LLMSettings(_Section):
    """The language model. A model of a function takes precedence over the one for all functions."""

    model: ModelName | None = None
    recognition: FunctionSettings = FunctionSettings()
    chat: FunctionSettings = FunctionSettings()
    correction: FunctionSettings = FunctionSettings()
    conversation: FunctionSettings = FunctionSettings()

    def functions(self) -> dict[str, FunctionSettings]:
        """The settings by function, named as in `Settings`, for example `chat` for `model_chat`."""
        return {name: value for name, value in self if isinstance(value, FunctionSettings)}


class StoredSettings(_Section):
    """Content of the settings file. A missing section was never saved."""

    version: int = FORMAT_VERSION
    llm: LLMSettings | None = None


class _Header(BaseModel):
    version: int


class SettingsStore:
    """Reads and writes the settings file in a folder."""

    def __init__(self, folder: Path):
        self.path = folder / FILE_NAME

    def load(self) -> StoredSettings:
        """The stored settings, empty ones if nothing was saved yet.

        Raises:
            StoreError: If the file is damaged, not readable or from a newer version of the app.
        """
        content = read_private(self.path)
        if content is None:
            return StoredSettings()
        try:
            if _Header.model_validate_json(content).version > FORMAT_VERSION:
                raise StoreError(f"The settings in {self.path} are from a newer version of the app.")
            return StoredSettings.model_validate_json(content)
        except ValidationError as exc:
            logger.error("Invalid settings in %s: %s", self.path, exc)
            raise StoreError(f"The settings in {self.path} are damaged.") from exc

    def save(self, settings: StoredSettings) -> None:
        """Replace the stored settings.

        Raises:
            StoreError: If writing fails, or if `load()` rejects the present file, which then stays unchanged.
        """
        self.load()
        write_private(self.path, settings.model_dump_json(indent=2, exclude_none=True).encode())

    def discard(self) -> None:
        """Set a file aside that `load()` rejects. A usable one stays. Raises StoreError if this fails."""
        try:
            self.load()
        except StoreError:
            set_aside(self.path)
