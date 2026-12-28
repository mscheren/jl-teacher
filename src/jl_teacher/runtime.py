"""The settings and the clients that depend on them. They can be replaced while the app runs."""

import threading
from collections.abc import Callable
from dataclasses import dataclass

from jl_teacher.config import Settings
from jl_teacher.dictionary.client import Dictionary
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.client import LLMClient
from jl_teacher.speech.transcription import Transcriber


@dataclass(frozen=True)
class Runtime:
    """Clients that were created with the same settings."""

    settings: Settings
    llm: LLMClient
    transcriber: Transcriber | None  # None: speech to text is switched off
    dictionary: Dictionary

    def assistant(self) -> Assistant:
        """The model with the settings of this runtime.

        Returns:
            An assistant that uses `llm` directly, for work outside of a request.
        """
        return Assistant(self.llm, self.settings)


class RuntimeHolder:
    """The current runtime. A request takes it once, so it never mixes old and new settings.

    Replaced clients are not closed, because running requests still use them. They are released with the last request.
    """

    def __init__(self, load: Callable[[], Settings], build: Callable[[Settings], Runtime]):
        """`load` returns the current settings, `build` creates the clients for them."""
        self._load = load
        self._build = build
        self._lock = threading.Lock()
        self._runtime = build(load())

    def current(self) -> Runtime:
        """The runtime for a new request.

        Returns:
            The runtime. The request keeps it until its end.
        """
        return self._runtime

    def replace(self) -> None:
        """Load the settings again for all requests that start from now on. If this fails, the old ones stay in use."""
        with self._lock:
            self._runtime = self._build(self._load())
