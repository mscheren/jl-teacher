"""Optional parameters that a model accepts: start values from the presets, corrected by the errors of the API."""

import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

AnswerFormat = Literal["json_schema", "json_object", "prompt"]

MAX_REMEMBERED = 200  # models. The oldest ones are forgotten.
# How the APIs name a parameter in the message about an invalid request
TEMPERATURE = re.compile("temperature", re.IGNORECASE)
EFFORT = re.compile(r"reasoning[_. ]?effort|thinking", re.IGNORECASE)  # Gemini calls it thinking level
FORMAT = re.compile(r"response[_ ](format|schema)|json[_ ](schema|object)|structured output|schema", re.IGNORECASE)


@dataclass(frozen=True)
class Capabilities:
    """What a model accepts."""

    formats: tuple[AnswerFormat, ...] = ("json_schema", "json_object", "prompt")  # best first, the first one is used
    temperature: bool = True
    rejected_efforts: frozenset[str] = frozenset()

    @property
    def answer_format(self) -> AnswerFormat:
        """How a structured answer is requested."""
        return self.formats[0]

    def without_rejected(self, payload: Mapping[str, Any], message: str) -> "Capabilities | None":
        """The capabilities without the parameter that the API rejected.

        Args:
            payload: The rejected request.
            message: The response of the API.

        Returns:
            The remaining capabilities, None if the API did not reject an optional parameter.
        """
        if "temperature" in payload and TEMPERATURE.search(message):
            return replace(self, temperature=False)
        if "reasoning_effort" in payload and EFFORT.search(message):
            return replace(self, rejected_efforts=self.rejected_efforts | {payload["reasoning_effort"]})
        if "response_format" in payload and FORMAT.search(message):
            return replace(self, formats=self.formats[1:])
        return None


class CapabilityMemory:
    """The capabilities that were found out, by address and model. They are kept until the app ends."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._known: dict[tuple[str, str], Capabilities] = {}  # oldest first

    def get(self, base_url: str, model: str) -> Capabilities | None:
        """The capabilities of a model.

        Args:
            base_url: The address of the API.
            model: The id of the model.

        Returns:
            The capabilities, None if they are not known.
        """
        with self._lock:
            return self._known.get((base_url, model))

    def forget(self, base_url: str, model: str) -> None:
        """Start again with the start values for a model.

        Args:
            base_url: The address of the API.
            model: The id of the model.
        """
        with self._lock:
            self._known.pop((base_url, model), None)

    def set(self, base_url: str, model: str, capabilities: Capabilities) -> None:
        """Remember the capabilities of a model.

        Args:
            base_url: The address of the API.
            model: The id of the model.
            capabilities: What the model has accepted.
        """
        with self._lock:
            self._known[base_url, model] = capabilities
            if len(self._known) > MAX_REMEMBERED:
                del self._known[next(iter(self._known))]
