"""Settings from the UI, stored as JSON next to the database. Secrets are kept separately, see secret_store.py."""

import logging
import re
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError

from jl_teacher.catalogue import InvalidValueError, Text, languages
from jl_teacher.files import StoreError, read_private, set_aside, write_private
from jl_teacher.llm.providers import ProviderId
from jl_teacher.repository.sessions import FUNCTIONS, Kind
from jl_teacher.speech.services import SpeechChoice, SpeechServiceId
from jl_teacher.storage.connection import Connection
from jl_teacher.urls import normalized_base_url

logger = logging.getLogger(__name__)

FILE_NAME = "settings.json"
FORMAT_VERSION = 9  # increase it with every change of the models below, because unknown fields are rejected

Effort = Literal["low", "medium", "high"]
ModelFunction = Literal["recognition", "chat", "correction", "conversation", "focus"]  # fields of LLMSettings
MODEL_FUNCTIONS: tuple[ModelFunction, ...] = get_args(ModelFunction)
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


BaseUrl = Annotated[str, StringConstraints(max_length=500), AfterValidator(normalized_base_url)]


def _check_time(value: str) -> str:
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise InvalidValueError(Text("settings.no_time"))
    return value


def _check_choice[T](values: tuple[T, ...]) -> tuple[T, ...]:
    if not values:
        raise InvalidValueError(Text("settings.no_choice"))
    return tuple(dict.fromkeys(values))


def _check_function(value: Kind) -> Kind:
    if value not in FUNCTIONS:
        raise InvalidValueError(Text("settings.no_function"))
    return value


def _check_language(value: str) -> str:
    if value not in languages():
        raise InvalidValueError(Text("settings.no_language"))
    return value


Language = Annotated[str, AfterValidator(_check_language)]  # of the interface, see catalogue.py
Function = Annotated[Kind, AfterValidator(_check_function)]
Time = Annotated[str, AfterValidator(_check_time)]  # local time, for example 06:00
Weekday = Annotated[int, Field(ge=0, le=6)]  # 0: Monday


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
    focus: FunctionSettings = FunctionSettings()  # not set: as for the chat

    def functions(self) -> dict[ModelFunction, FunctionSettings]:
        """The settings by function.

        Returns:
            One entry for each of MODEL_FUNCTIONS.
        """
        return {name: getattr(self, name) for name in MODEL_FUNCTIONS}


class SpeechServiceSettings(_Section):
    """One service for speech to text."""

    base_url: BaseUrl | None = None
    model: ModelName | None = None


class SpeechSettings(_Section):
    """Speech to text."""

    service: SpeechChoice | None = None  # None: the one that fits the provider of the language model
    services: dict[SpeechServiceId, SpeechServiceSettings] = {}


class FocusSettings(_Section):
    """What the learning focus is made of and how it is written."""

    days: int = Field(default=7, ge=1, le=90)
    max_sessions: int = Field(default=20, ge=1, le=50)
    kinds: Annotated[tuple[Function, ...], AfterValidator(_check_choice)] = FUNCTIONS
    points: int = Field(default=3, ge=1, le=10)
    goal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class ReminderSettings(_Section):
    """When the learning focus is created automatically and shown as a notification."""

    is_on: bool = False
    summary_time: Time = "06:00"
    alert_times: tuple[Time, ...] = Field(default=("08:00",), min_length=1, max_length=10)
    weekdays: Annotated[tuple[Weekday, ...], AfterValidator(_check_choice)] = tuple(range(7))
    skip_unchanged: bool = True  # no alert without new sessions
    show_text: bool = False  # on the lock screen
    is_exact: bool = False  # alerts on time, needs a permission


class StoredSettings(_Section):
    """Content of the settings file."""

    version: int = FORMAT_VERSION
    language: Language | None = None  # None: as in Settings
    provider: ProviderId | None = None  # the one in use, None: not selected in the UI
    providers: dict[ProviderId, LLMSettings] = {}
    speech: SpeechSettings = SpeechSettings()
    focus: FocusSettings = FocusSettings()
    reminders: ReminderSettings = ReminderSettings()
    storage: Connection | None = None  # None: the sessions stay on this device


class _Header(BaseModel):
    version: int


_CONTENT = TypeAdapter(dict[str, Any])


def _upgraded(content: dict[str, Any], version: int) -> dict[str, Any]:
    """The content in the present format."""
    focus = content.get("focus")
    if isinstance(focus, dict):
        focus = dict(focus)
        if version < 7 and isinstance(focus.get("kinds"), list):  # without the dictionary
            focus["kinds"] = [*focus["kinds"], Kind.DICTIONARY]
        if version < 9:  # with a language of its own
            focus.pop("language", None)
        content = {**content, "focus": focus}
    if content.get("language") not in list(languages()):  # its file was removed
        content = {**content, "language": None}
    return {**content, "version": FORMAT_VERSION}


class SettingsStore:
    """Reads and writes the settings file in a folder."""

    def __init__(self, folder: Path):
        self.path = folder / FILE_NAME

    def load(self) -> StoredSettings:
        """The stored settings.

        Returns:
            The settings, empty ones if nothing was saved yet.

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
                raise StoreError(Text("file.settings_newer", path=self.path))
            return StoredSettings.model_validate(_upgraded(values, version))
        except ValidationError as exc:
            logger.error("Invalid settings in %s: %s", self.path, exc)
            raise StoreError(Text("file.settings_damaged", path=self.path)) from exc

    def save(self, settings: StoredSettings) -> None:
        """Replace the stored settings.

        Args:
            settings: The new content of the file.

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
