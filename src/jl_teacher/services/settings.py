"""The settings from the UI: what is stored, what applies without it, and changes."""

import logging
from contextlib import suppress
from dataclasses import replace
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

from jl_teacher.catalogue import InvalidValueError, Text
from jl_teacher.config import Settings
from jl_teacher.files import StoreError
from jl_teacher.levels import Level
from jl_teacher.llm.providers import ProviderId
from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.services.settings_state import SettingsState, settings_state
from jl_teacher.settings_merge import key_names, merge_stored
from jl_teacher.settings_store import (
    FocusSettings,
    Language,
    LearnerSettings,
    LLMSettings,
    ReminderSettings,
    SettingsStore,
    SpeechSettings,
    StoredSettings,
)
from jl_teacher.storage.connection import Connection
from jl_teacher.storage.factory import secret_names

logger = logging.getLogger(__name__)

MAX_KEY_LENGTH = 1000


def _check_key(value: str) -> str:
    """The key is sent in an HTTP header, which cannot contain other characters."""
    key = value.strip()
    if len(key) > MAX_KEY_LENGTH or not all("!" <= char <= "~" for char in key):
        raise InvalidValueError(Text("settings.not_a_key"))
    return key


def _check_not_empty(key: str) -> str:
    if not key:
        raise InvalidValueError(Text("setup.key_missing"))
    return key


ApiKey = Annotated[str, AfterValidator(_check_key)]


class IncompleteSettings(ValueError):
    """Values without a default are missing. `fields` contains texts for users by field name."""

    def __init__(self, fields: dict[str, Text]):
        super().__init__("Values are missing.")
        self.fields = fields


class SettingsUpdate(BaseModel):
    """New values from the UI: all sections, and of the providers the one that is then used."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    language: Language | None  # None: the one without a choice
    level: Level
    provider: ProviderId
    llm: LLMSettings
    speech: SpeechSettings
    learner: LearnerSettings
    focus: FocusSettings
    reminders: ReminderSettings
    api_key: ApiKey | None = None  # for the address of the provider. None: keep the stored key, empty: remove it
    speech_api_key: ApiKey | None = None  # for the address of the speech service


class KeyUpdate(BaseModel):
    """The key from the guided setup."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    provider: ProviderId
    api_key: Annotated[ApiKey, AfterValidator(_check_not_empty)]


class ProfileUpdate(BaseModel):
    """What the user chooses at the first start."""

    model_config = ConfigDict(extra="forbid")

    language: Language
    level: Level | None  # None: not chosen yet


def _check_complete(settings: Settings, needs_model: bool) -> None:
    """Raise IncompleteSettings if a value without a default is missing."""
    fields: dict[str, Text] = {}
    if not settings.llm_base_url:
        fields["llm.base_url"] = Text("settings.no_address")
    if needs_model and not all(options.model for options in settings.models.values()):
        fields["llm.model"] = Text("settings.no_model")
    if fields:
        raise IncompleteSettings(fields)


def _entered_keys(update: SettingsUpdate, settings: Settings) -> dict[str, str]:
    """The new keys by name. For a common host, the key of the language model counts."""
    keys = {}
    if update.speech_api_key is not None and settings.speech_service != "off":
        keys[llm_key_name(settings.speech_base_url)] = update.speech_api_key
    if update.api_key is not None:
        keys[llm_key_name(settings.llm_base_url)] = update.api_key
    return keys


class SettingsService:
    """Combines the settings from .env with the ones from the UI."""

    def __init__(self, base: Settings, store: SettingsStore, secrets: SecretStore):
        self._base = base
        self._store = store
        self._secrets = secrets

    def effective(self) -> Settings:
        """The settings that apply.

        Returns:
            The settings, without the values from the UI if these cannot be read.
        """
        try:
            return merge_stored(self._base, self._store.load(), self._secrets)
        except StoreError as exc:
            logger.error("The settings from the UI are not used: %s", exc)
            return self._base

    def draft(self, update: SettingsUpdate, needs_model: bool = True) -> Settings:
        """The settings that would apply after an update.

        Args:
            update: The values from the UI.
            needs_model: False: a missing model is no error.

        Returns:
            The settings. Nothing is stored.

        Raises:
            IncompleteSettings: If a value without a default is missing.
            StoreError: If the stored values cannot be read.
        """
        settings = merge_stored(self._base, self._changed(self._store.load(), update), self._secrets)
        _check_complete(settings, needs_model)
        keys = _entered_keys(update, settings)
        return replace(
            settings,
            llm_api_key=keys.get(llm_key_name(settings.llm_base_url)) or settings.llm_api_key,
            speech_api_key=keys.get(llm_key_name(settings.speech_base_url)) or settings.speech_api_key,
        )

    @staticmethod
    def _changed(stored: StoredSettings, update: SettingsUpdate) -> StoredSettings:
        providers = {**stored.providers, update.provider: update.llm}
        return StoredSettings(
            language=update.language,
            level=update.level,
            provider=update.provider,
            providers=providers,
            speech=update.speech,
            learner=update.learner,
            focus=update.focus,
            reminders=update.reminders,
            storage=stored.storage,
        )

    def state(self) -> SettingsState:
        """The settings for the UI.

        Returns:
            The stored values and the ones that apply without them.
        """
        try:
            stored = self._store.load()
            has_key = {name: bool(self._secrets.get(name)) for name in key_names(self._base, stored)}
        except StoreError as exc:
            return settings_state(self._base, StoredSettings(), {}, exc.text)
        return settings_state(self._base, stored, has_key)

    def update(self, update: SettingsUpdate) -> None:
        """Store all values or none. The key of an address that is not used anymore is removed.

        Args:
            update: The values from the UI.

        Raises:
            IncompleteSettings: See `draft()`.
            StoreError: If the stored values cannot be read or written.
        """
        settings = self.draft(update)
        stored = self._store.load()
        new = self._changed(stored, update)
        keys = dict.fromkeys(key_names(self._base, stored) - key_names(self._base, new), "")
        self._save(new, keys | _entered_keys(update, settings))

    def needs_profile(self) -> bool:
        """Whether the user has to choose a level.

        Returns:
            False also if the stored values cannot be read, because the settings page has to repair them first.
        """
        try:
            return self._base.level is None and self._store.load().level is None
        except StoreError:
            return False

    def set_profile(self, profile: ProfileUpdate) -> None:
        """Store language and level. All other values stay.

        Args:
            profile: The choice of the user.

        Raises:
            StoreError: If the stored values cannot be read or written.
        """
        language = None if profile.language == self._base.language else profile.language
        changes = {"language": language, "level": profile.level}
        self._save(self._store.load().model_copy(update=changes), {})

    def draft_key(self, update: KeyUpdate) -> Settings:
        """The settings that would apply with a key from the guided setup.

        Args:
            update: The provider, which is then used, and its key.

        Returns:
            The settings. Nothing is stored.

        Raises:
            IncompleteSettings: If a value without a default is missing for the provider.
            StoreError: If the stored values cannot be read.
        """
        stored = self._store.load().model_copy(update={"provider": update.provider})
        settings = merge_stored(self._base, stored, self._secrets)
        _check_complete(settings, needs_model=True)
        return replace(settings, llm_api_key=update.api_key)

    def set_key(self, update: KeyUpdate) -> None:
        """Store a provider and its key. All other values stay.

        Args:
            update: The choice of the user.

        Raises:
            IncompleteSettings: See `draft_key()`.
            StoreError: If the stored values cannot be read or written.
        """
        name = llm_key_name(self.draft_key(update).llm_base_url)
        self._save(self._store.load().model_copy(update={"provider": update.provider}), {name: update.api_key})

    def set_storage(self, connection: Connection | None, secrets: dict[str, str] | None = None) -> None:
        """Store the connection to a cloud storage and its secrets by name. The previous ones are removed.

        Args:
            connection: The storage, None to disconnect.
            secrets: The new secrets by name.

        Raises:
            StoreError: If the stored values cannot be read or written.
        """
        stored = self._store.load()
        new = stored.model_copy(update={"storage": connection})
        self._save(new, dict.fromkeys(secret_names(stored.storage), "") | (secrets or {}))

    def secret(self, name: str) -> str | None:
        """A stored secret.

        Args:
            name: The name of the secret.

        Returns:
            The value, None if it is not set.

        Raises:
            StoreError: If the secrets cannot be read.
        """
        return self._secrets.get(name)

    def reset(self) -> None:
        """Remove all values and keys, also the connection to a cloud storage.

        Raises:
            StoreError: If this fails.
        """
        stored = self._store.load()
        names = key_names(self._base, stored) | secret_names(stored.storage)
        self._save(StoredSettings(), dict.fromkeys(names, ""))

    def _save(self, settings: StoredSettings, keys: dict[str, str]) -> None:
        """Store the settings and the keys by name (empty: remove the key), all or none."""
        previous = {name: self._secrets.get(name) or "" for name in keys}
        try:
            self._set_keys(keys)
            self._store.save(settings)
        except StoreError:
            with suppress(StoreError):  # the first error is the reason
                self._set_keys(previous)
            raise
        logger.info("Settings changed")

    def _set_keys(self, keys: dict[str, str]) -> None:
        for name, key in keys.items():
            if key:
                self._secrets.set(name, key)
            else:
                self._secrets.delete(name)

    def discard(self) -> None:
        """Set stored files aside that cannot be read, so that new values can be saved.

        Raises:
            StoreError: If this fails.
        """
        self._store.discard()
        self._secrets.discard()
