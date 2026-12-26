"""Settings from the UI, stored as JSON next to the database. Secrets are kept separately, see secret_store.py."""

import logging
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, TypeAdapter, ValidationError
from pydantic_core import PydanticCustomError

from jl_teacher.files import StoreError, read_private, set_aside, write_private
from jl_teacher.llm.providers import ProviderId
from jl_teacher.speech.services import SpeechChoice, SpeechServiceId
from jl_teacher.urls import normalized_base_url

logger = logging.getLogger(__name__)

FILE_NAME = "settings.json"
FORMAT_VERSION = 2  # increase it with every change of the models below, because unknown fields are rejected

Effort = Literal["low", "medium", "high"]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _check_url(value: str) -> str:
    try:
        return normalized_base_url(value)
    except ValueError as exc:
        raise PydanticCustomError("base_url", "{reason}", {"reason": str(exc)}) from exc


BaseUrl = Annotated[str, StringConstraints(max_length=500), AfterValidator(_check_url)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FunctionSettings(_Section):
    """Model and reasoning effort of one function. None: not set in the UI."""

    model: ModelName | None = None
    effort: Literal["", Effort] | None = None  # empty: the parameter is not sent


class LLMSettings(_Section):
    """One provider. A model of a function takes precedence over the one for all functions."""

    base_url: BaseUrl | None = None
    model: ModelName | None = None
    recognition: FunctionSettings = FunctionSettings()
    chat: FunctionSettings = FunctionSettings()
    correction: FunctionSettings = FunctionSettings()
    conversation: FunctionSettings = FunctionSettings()

    def functions(self) -> dict[str, FunctionSettings]:
        """The settings by function, named as in `Settings`, for example `chat` for `model_chat`."""
        return {name: value for name, value in self if isinstance(value, FunctionSettings)}


class SpeechServiceSettings(_Section):
    """One service for speech to text."""

    base_url: BaseUrl | None = None
    model: ModelName | None = None


class SpeechSettings(_Section):
    """Speech to text."""

    service: SpeechChoice | None = None  # None: the one that fits the provider of the language model
    services: dict[SpeechServiceId, SpeechServiceSettings] = {}


class StoredSettings(_Section):
    """Content of the settings file."""

    version: int = FORMAT_VERSION
    provider: ProviderId | None = None  # the one in use, None: not selected in the UI
    providers: dict[ProviderId, LLMSettings] = {}
    speech: SpeechSettings = SpeechSettings()


class _Header(BaseModel):
    version: int


_CONTENT = TypeAdapter(dict[str, Any])


def _upgraded(content: dict[str, Any], version: int) -> dict[str, Any]:
    """The content in the present format. Version 1 had one section `llm` for Gemini."""
    if version == 1:
        llm = content.get("llm")
        return {"providers": {} if llm is None else {"gemini": llm}}
    return content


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
            values = _CONTENT.validate_json(content)
            version = _Header.model_validate(values).version
            if version > FORMAT_VERSION:
                raise StoreError(f"The settings in {self.path} are from a newer version of the app.")
            return StoredSettings.model_validate(_upgraded(values, version))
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
