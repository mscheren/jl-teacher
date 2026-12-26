"""The settings and the clients that depend on them. They can be replaced while the app runs."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

from jl_teacher.config import Settings, merge_stored
from jl_teacher.dictionary.client import KanjiDictionary
from jl_teacher.files import StoreError
from jl_teacher.llm.client import LLMClient
from jl_teacher.secret_store import FileSecretStore
from jl_teacher.settings_store import SettingsStore
from jl_teacher.speech.transcription import Transcriber

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Runtime:
    """Clients that were created with the same settings."""

    settings: Settings
    llm: LLMClient
    transcriber: Transcriber
    dictionary: KanjiDictionary


class RuntimeHolder:
    """The current runtime. A request takes it once, so it never mixes old and new settings.

    Replaced clients are not closed, because running requests still use them. They are released with the last request.
    """

    def __init__(self, settings: Settings, build: Callable[[Settings], Runtime]):
        self._build = build
        self._lock = threading.Lock()
        self._runtime = build(settings)

    def current(self) -> Runtime:
        """The runtime for a new request."""
        return self._runtime

    def replace(self, settings: Settings) -> None:
        """Use other settings for all requests that start from now on. If this fails, the old ones stay in use."""
        with self._lock:
            self._runtime = self._build(settings)


def with_stored(settings: Settings) -> Settings:
    """The settings with the values from the UI, or unchanged if these cannot be read."""
    folder = settings.db_path.parent
    try:
        return merge_stored(settings, SettingsStore(folder).load(), FileSecretStore(folder))
    except StoreError as exc:
        logger.error("The settings from the UI are not used: %s", exc)
        return settings
