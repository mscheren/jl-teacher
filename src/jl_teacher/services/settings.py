"""The settings from the UI: what is stored, what applies without it, and changes."""

import logging
from contextlib import suppress
from dataclasses import replace
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict
from pydantic_core import PydanticCustomError

from jl_teacher.config import Settings
from jl_teacher.files import StoreError
from jl_teacher.llm.providers import ProviderId
from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.services.settings_state import SettingsState, settings_state
from jl_teacher.settings_merge import key_names, merge_stored
from jl_teacher.settings_store import LLMSettings, SettingsStore, StoredSettings

logger = logging.getLogger(__name__)

MAX_KEY_LENGTH = 1000


def _check_key(value: str) -> str:
    """The key is sent in an HTTP header, which cannot contain other characters."""
    key = value.strip()
    if len(key) > MAX_KEY_LENGTH or not all("!" <= char <= "~" for char in key):
        raise PydanticCustomError("api_key", "This is not an API key. Please copy it again.")
    return key


class IncompleteSettings(ValueError):
    """Values without a default are missing. `fields` contains messages for users by field name."""

    def __init__(self, fields: dict[str, str]):
        super().__init__("Values are missing.")
        self.fields = fields


class SettingsUpdate(BaseModel):
    """New values from the UI for one provider, which is then used."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    provider: ProviderId
    llm: LLMSettings
    api_key: Annotated[str, AfterValidator(_check_key)] | None = None  # None: keep the stored key, empty: remove it


class SettingsService:
    """Combines the settings from .env with the ones from the UI."""

    def __init__(self, base: Settings, store: SettingsStore, secrets: SecretStore):
        self._base = base
        self._store = store
        self._secrets = secrets

    def effective(self) -> Settings:
        """The settings that apply. Without the values from the UI if these cannot be read."""
        try:
            return merge_stored(self._base, self._store.load(), self._secrets)
        except StoreError as exc:
            logger.error("The settings from the UI are not used: %s", exc)
            return self._base

    def draft(self, update: SettingsUpdate, needs_model: bool = True) -> Settings:
        """The settings that would apply after an update.

        Raises:
            IncompleteSettings: If a value without a default is missing.
            StoreError: If the stored values cannot be read.
        """
        settings = merge_stored(self._base, self._changed(self._store.load(), update), self._secrets)
        fields = {}
        if not settings.llm_base_url:
            fields["llm.base_url"] = "Please enter the address."
        if needs_model and not all(getattr(settings, f"model_{name}") for name in update.llm.functions()):
            fields["llm.model"] = "Please enter a model."
        if fields:
            raise IncompleteSettings(fields)
        return replace(settings, llm_api_key=update.api_key) if update.api_key else settings

    @staticmethod
    def _changed(stored: StoredSettings, update: SettingsUpdate) -> StoredSettings:
        providers = {**stored.providers, update.provider: update.llm}
        return stored.model_copy(update={"provider": update.provider, "providers": providers})

    def state(self) -> SettingsState:
        """The stored values and the ones that apply without them."""
        try:
            stored = self._store.load()
            has_key = {name: bool(self._secrets.get(name)) for name in key_names(self._base, stored)}
        except StoreError as exc:
            return settings_state(self._base, StoredSettings(), {}, str(exc))
        return settings_state(self._base, stored, has_key)

    def update(self, update: SettingsUpdate) -> None:
        """Store all values or none. The key of an address that is not used anymore is removed.

        Raises:
            IncompleteSettings: See `draft()`.
            StoreError: If the stored values cannot be read or written.
        """
        base_url = self.draft(update).llm_base_url
        stored = self._store.load()
        new = self._changed(stored, update)
        keys = dict.fromkeys(key_names(self._base, stored) - key_names(self._base, new), "")
        if update.api_key is not None:
            keys[llm_key_name(base_url)] = update.api_key
        self._save(new, keys)

    def reset(self) -> None:
        """Remove the values and the keys of all providers. Raises StoreError if this fails."""
        stored = self._store.load()
        new = stored.model_copy(update={"provider": None, "providers": {}})
        self._save(new, dict.fromkeys(key_names(self._base, stored), ""))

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
