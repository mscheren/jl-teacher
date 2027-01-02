"""Settings from the UI, stored as JSON next to the database. Secrets are kept separately, see secret_store.py."""

import logging
import re
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError

from jl_teacher.catalogue import InvalidValueError, Text, languages
from jl_teacher.files import StoreError, read_private, set_aside, write_private
from jl_teacher.levels import Level
from jl_teacher.llm.providers import ProviderId
from jl_teacher.repository.sessions import FUNCTIONS, Kind
from jl_teacher.speech.services import SpeechChoice, SpeechServiceId
from jl_teacher.storage.connection import Connection
from jl_teacher.urls import normalized_base_url

logger = logging.getLogger(__name__)

FILE_NAME = "settings.json"
FORMAT_VERSION = 11  # increase it with every change of the models below, because unknown fields are rejected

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
Weekday = Annotated[int, Field(ge=0, le=6)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)  # errors are logged


class FunctionSettings(_Section):
    """Model and reasoning effort of one function."""

    model: ModelName | None = Field(
        default=None, description="None: the model for all functions, for the focus the one of the chat."
    )
    effort: Literal["", Effort] | None = Field(
        default=None, description="Empty: the parameter is not sent. None: as in .env, for the focus as for the chat."
    )


class LLMSettings(_Section):
    """One provider. A model of a function takes precedence over the one for all functions."""

    base_url: BaseUrl | None = Field(default=None, description="None: the address of the preset or of .env.")
    model: ModelName | None = Field(
        default=None, description="For functions without a model of their own. None: as in .env."
    )
    recognition: FunctionSettings = Field(default=FunctionSettings(), description="Images, needs a vision model.")
    chat: FunctionSettings = Field(default=FunctionSettings(), description="Questions and the dictionary.")
    correction: FunctionSettings = Field(default=FunctionSettings(), description="Text correction.")
    conversation: FunctionSettings = Field(default=FunctionSettings(), description="Conversation partner.")
    focus: FunctionSettings = Field(default=FunctionSettings(), description="Learning focus. Not set: as for the chat.")

    def functions(self) -> dict[ModelFunction, FunctionSettings]:
        """The settings by function.

        Returns:
            One entry for each of MODEL_FUNCTIONS.
        """
        return {name: getattr(self, name) for name in MODEL_FUNCTIONS}


class SpeechServiceSettings(_Section):
    """One service for speech to text."""

    base_url: BaseUrl | None = Field(default=None, description="None: the address of the preset or of .env.")
    model: ModelName | None = Field(default=None, description="None: the model of the preset or of .env.")


class SpeechSettings(_Section):
    """Speech to text."""

    service: SpeechChoice | None = Field(
        default=None, description="None: the one of .env, or the one that fits another provider."
    )
    services: dict[SpeechServiceId, SpeechServiceSettings] = Field(default={}, description="Values per service.")


class LearnerSettings(_Section):
    """What the learner says about themselves, in any language and part of prompts. Empty: unknown."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] = Field(
        default="", description="How a conversation partner addresses the learner. Never logged."
    )
    profession: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = Field(
        default="", description="Profession or studies."
    )
    goal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        default="", description="What the learner wants to achieve."
    )


class FocusSettings(_Section):
    """What the learning focus is made of and how it is written."""

    days: int = Field(default=7, ge=1, le=90, description="Length of the period.")
    max_sessions: int = Field(
        default=20, ge=1, le=50, description="Only the newest ones. Words and impressions have limits of their own."
    )
    kinds: Annotated[tuple[Function, ...], AfterValidator(_check_choice)] = Field(
        default=FUNCTIONS, description="Functions whose sessions are used."
    )
    points: int = Field(default=3, ge=1, le=10, description="The most points, including words and impressions.")


class ReminderSettings(_Section):
    """When the learning focus is created automatically and shown as a notification."""

    is_on: bool = Field(default=False, description="Whether the learning focus is created automatically.")
    summary_time: Time = Field(default="06:00", description="When the learning focus is created.")
    alert_times: tuple[Time, ...] = Field(
        default=("08:00",), min_length=1, max_length=10, description="When notifications are shown."
    )
    weekdays: Annotated[tuple[Weekday, ...], AfterValidator(_check_choice)] = Field(
        default=tuple(range(7)), description="Days of the schedule, 0 is Monday."
    )
    skip_unchanged: bool = Field(default=True, description="No notification if the last summary had nothing new.")
    show_text: bool = Field(default=False, description="Whether the lock screen shows the content of a notification.")
    is_exact: bool = Field(default=False, description="Notifications at the exact time, which needs a permission.")


class StoredSettings(_Section):
    """Content of the settings file."""

    version: int = Field(default=FORMAT_VERSION, description="Format of the file.")
    language: Language | None = Field(default=None, description="Language of the interface. None: see `Settings`.")
    level: Level | None = Field(default=None, description="Level of the learner. None: not chosen yet.")
    learner: LearnerSettings = Field(default=LearnerSettings(), description="What the learner says about themselves.")
    provider: ProviderId | None = Field(default=None, description="The one in use. None: the one of .env.")
    providers: dict[ProviderId, LLMSettings] = Field(default={}, description="Values per provider.")
    speech: SpeechSettings = Field(default=SpeechSettings(), description="Speech to text.")
    focus: FocusSettings = Field(default=FocusSettings(), description="Content of the learning focus.")
    reminders: ReminderSettings = Field(default=ReminderSettings(), description="Schedule of the learning focus.")
    storage: Connection | None = Field(default=None, description="None: the sessions stay on this device.")


class _Header(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)  # errors are logged

    version: int


_CONTENT = TypeAdapter(dict[str, Any], config=ConfigDict(hide_input_in_errors=True))


def _upgraded(content: dict[str, Any], version: int) -> dict[str, Any]:
    """The content in the present format."""
    focus = content.get("focus")
    if isinstance(focus, dict):
        focus = dict(focus)
        if version < 7 and isinstance(focus.get("kinds"), list):  # without the dictionary
            focus["kinds"] = [*focus["kinds"], Kind.DICTIONARY]
        if version < 9:  # with a language of its own
            focus.pop("language", None)
        if version < 11 and "goal" in focus:  # was part of the focus
            content = {**content, "learner": {"goal": focus.pop("goal")}}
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
