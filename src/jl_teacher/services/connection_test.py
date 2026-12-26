"""Test whether the address, the key and the models of a provider work, with one small request per function."""

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, TypedDict, get_args

from jl_teacher.audio import Recording
from jl_teacher.config import Settings
from jl_teacher.images import validate_image
from jl_teacher.kana import contains_japanese
from jl_teacher.llm.capabilities import Capabilities, CapabilityMemory
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import InvalidRequestError, LLMError, UnusableAnswerError
from jl_teacher.llm.prompts.connection_test import IMAGE_SYSTEM, STRUCTURED_SYSTEM, STRUCTURED_USER, TEXT_USER
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.llm.schemas.connection_test import TestAnswer
from jl_teacher.speech.transcription import Transcriber

logger = logging.getLogger(__name__)

SAMPLES = Path(__file__).parents[1] / "samples"
IMAGE_TEXT = "駅"  # in samples/kanji.png

Status = Literal["ok", "warning", "error"]
Function = Literal["chat", "correction", "conversation", "focus", "recognition"]
Tested = Function | Literal["speech"]


class Check(TypedDict):
    """The result for one function."""

    function: Tested
    status: Status
    message: str  # for users, empty if there is nothing to say


class ConnectionTest:
    """Sends the requests and remembers what the models accept.

    The client adapts its requests to error messages that name a parameter. The test also handles other messages, and
    models that ignore the format of the answer, by leaving out one parameter after the other.
    """

    def __init__(self, llm: LLMClient, transcriber: Transcriber | None, memory: CapabilityMemory, settings: Settings):
        """`llm` has to use `memory`. Without `transcriber`, speech input is not tested."""
        self._llm = llm
        self._transcriber = transcriber
        self._memory = memory
        self._settings = settings

    def run(self) -> list[Check]:
        """The results by function. Without a text answer, the other functions of the language model are not tested."""
        for function in get_args(Function):
            self._memory.forget(self._settings.llm_base_url, self._model(function))
        checks = [self._check("chat", "error", self._text)]
        if checks[0]["status"] != "error":
            checks += self._structured_checks()
        if self._transcriber is not None:
            checks.append(self._speech(self._transcriber))
        return checks

    def _structured_checks(self) -> list[Check]:
        checks: list[Check] = []
        known: dict[tuple[str, str | None], Check] = {}  # functions with the same options need only one request
        structured: tuple[Function, ...] = ("correction", "conversation", "focus")
        for function in structured:
            options = self._options(function)
            if options not in known:
                known[options] = self._check(function, "error", self._structured)
            checks.append({**known[options], "function": function})
        return [*checks, self._check("recognition", "warning", self._image)]

    @staticmethod
    def _speech(transcriber: Transcriber) -> Check:
        # "駅はどこですか。", spoken by Edge TTS
        recording = Recording((SAMPLES / "speech.mp3").read_bytes(), "audio/mpeg")
        try:
            text = transcriber.transcribe(recording)
        except LLMError as exc:
            return {"function": "speech", "status": "warning", "message": str(exc)}
        is_heard = contains_japanese(text)
        message = "" if is_heard else "The service did not understand the test recording."
        return {"function": "speech", "status": "ok" if is_heard else "warning", "message": message}

    def _model(self, function: Function) -> str:
        return str(getattr(self._settings, f"model_{function}"))

    def _options(self, function: Function) -> tuple[str, str | None]:
        return self._model(function), getattr(self._settings, f"reasoning_effort_{function}")

    def _capabilities(self, model: str) -> Capabilities:
        known = self._memory.get(self._settings.llm_base_url, model)
        return known or PROVIDERS[self._settings.llm_provider].capabilities

    def _check(self, function: Function, failure: Status, send: Callable[[str, str | None], None]) -> Check:
        """Send the request for a function. `failure` is the status if it fails."""
        model, effort = self._options(function)
        try:
            send(model, effort)
        except LLMError as exc:
            logger.warning("Connection test of %s with model %s failed: %s", function, model, exc)
            return {"function": function, "status": failure, "message": str(exc)}
        messages = []
        capabilities = self._capabilities(model)
        if effort in capabilities.rejected_efforts:
            messages.append(f'The model rejects the reasoning effort "{effort}". It is left out.')
        if function != "chat" and capabilities.answer_format != "json_schema":
            messages.append("The model does not guarantee the format of its answers. Errors are more likely.")
        return {"function": function, "status": "warning" if messages else "ok", "message": " ".join(messages)}

    def _text(self, model: str, effort: str | None) -> None:
        messages = [{"role": "user", "content": TEXT_USER}]

        def send() -> None:
            if not "".join(self._llm.stream(model, messages, effort)).strip():
                raise LLMError("The model returned an empty answer.")

        self._adapted(model, effort, send, is_structured=False)

    def _structured(self, model: str, effort: str | None) -> None:
        messages = [{"role": "system", "content": STRUCTURED_SYSTEM}, {"role": "user", "content": STRUCTURED_USER}]
        self._adapted(model, effort, lambda: self._llm.parse(model, messages, TestAnswer, effort), is_structured=True)

    def _image(self, model: str, effort: str | None) -> None:
        image = validate_image((SAMPLES / "kanji.png").read_bytes(), 100_000)
        content = [{"type": "image_url", "image_url": {"url": image.data_url()}}]
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": IMAGE_SYSTEM},
            {"role": "user", "content": content},
        ]
        if IMAGE_TEXT not in self._llm.parse(model, messages, TestAnswer, effort).answer:
            raise LLMError("The model did not read the Kanji in the test image.")

    def _adapted(self, model: str, effort: str | None, send: Callable[[], object], is_structured: bool) -> None:
        """Send a request, again with fewer parameters as long as it fails because of its content. Raises LLMError."""
        before = self._capabilities(model)
        while True:
            try:
                send()
                return
            except (InvalidRequestError, UnusableAnswerError) as exc:
                is_rejected = isinstance(exc, InvalidRequestError)
                weaker = _weaker(self._capabilities(model), effort if is_rejected else None, is_rejected, is_structured)
                if weaker is None:
                    self._memory.set(self._settings.llm_base_url, model, before)
                    raise
                self._memory.set(self._settings.llm_base_url, model, weaker)


def _weaker(
    capabilities: Capabilities, effort: str | None, is_rejected: bool, is_structured: bool
) -> Capabilities | None:
    """The next attempt after a failure without a known reason, None if there is nothing left to leave out."""
    if effort and effort not in capabilities.rejected_efforts:
        return replace(capabilities, rejected_efforts=capabilities.rejected_efforts | {effort})
    if is_rejected and is_structured and capabilities.temperature:
        return replace(capabilities, temperature=False)
    if is_structured and len(capabilities.formats) > 1:
        return replace(capabilities, formats=capabilities.formats[1:])
    return None
