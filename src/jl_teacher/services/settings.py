"""The settings from the UI: what is stored, what applies without it, and changes."""

import logging
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypedDict

from pydantic import AfterValidator, BaseModel, ConfigDict
from pydantic_core import PydanticCustomError

from jl_teacher.config import Settings, merge_stored
from jl_teacher.files import StoreError
from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.settings_store import LLMSettings, SettingsStore, StoredSettings

logger = logging.getLogger(__name__)

MAX_KEY_LENGTH = 1000


def _check_key(value: str) -> str:
    """The key is sent in an HTTP header, which cannot contain other characters."""
    key = value.strip()
    if len(key) > MAX_KEY_LENGTH or not all("!" <= char <= "~" for char in key):
        raise PydanticCustomError("api_key", "This is not an API key. Please copy it again.")
    return key


class SettingsUpdate(BaseModel):
    """New values from the UI."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    llm: LLMSettings | None  # None: remove the stored values
    api_key: Annotated[str, AfterValidator(_check_key)] | None = None  # None: keep the stored key, empty: remove it


class Fallback(TypedDict):
    """A value that applies if nothing is stored. An effort is empty if the parameter is not sent."""

    value: str
    source: Literal["env", "default"]


class SettingsState(TypedDict):
    """What the UI shows. The API key itself is never part of it."""

    problem: str | None  # why the stored settings are not used
    has_key: bool
    key_source: Literal["ui", "env"] | None
    llm: dict[str, Any]  # the stored LLMSettings
    fallback: dict[str, dict[Literal["model", "effort"], Fallback]]  # by function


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

    def _fallback(self, name: str) -> Fallback:
        value = getattr(self._base, name)
        return {"value": value or "", "source": "default" if value == getattr(Settings, name) else "env"}

    def state(self) -> SettingsState:
        """The stored values and the ones that apply without them."""
        problem: str | None = None
        try:
            stored, stored_key = self._store.load(), self._secrets.get(self._key_name())
        except StoreError as exc:
            stored, stored_key, problem = StoredSettings(), None, str(exc)
        llm = stored.llm or LLMSettings()
        env_key: Literal["env"] | None = "env" if self._base.gemini_api_key else None
        return {
            "problem": problem,
            "has_key": bool(stored_key or env_key),
            "key_source": "ui" if stored_key else env_key,
            "llm": llm.model_dump(),
            "fallback": {
                name: {
                    "model": self._fallback(f"model_{name}"),
                    "effort": self._fallback(f"reasoning_effort_{name}"),
                }
                for name in llm.functions()
            },
        }

    def _key_name(self) -> str:
        return llm_key_name(self._base.gemini_base_url)

    def update(self, update: SettingsUpdate) -> None:
        """Store all values or none.

        Raises:
            StoreError: If the stored values cannot be read or written.
        """
        stored = self._store.load()
        restore = self._store_key(update.api_key)
        try:
            self._store.save(stored.model_copy(update={"llm": update.llm}))
        except StoreError:
            restore()
            raise
        logger.info("Settings changed")

    def _store_key(self, key: str | None) -> Callable[[], None]:
        """Store or remove the key, see SettingsUpdate. Returns a function that undoes it."""
        previous = self._secrets.get(self._key_name())
        if key is None:
            return lambda: None
        self._set_key(key)
        return lambda: self._set_key(previous or "")

    def _set_key(self, key: str) -> None:
        if key:
            self._secrets.set(self._key_name(), key)
        else:
            self._secrets.delete(self._key_name())

    def discard(self) -> None:
        """Set stored files aside that cannot be read, so that new values can be saved.

        Raises:
            StoreError: If this fails.
        """
        self._store.discard()
        self._secrets.discard()
