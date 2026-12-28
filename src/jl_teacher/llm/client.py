"""LLM access behind a small protocol, implemented for OpenAI-compatible endpoints (fake in tests/fakes.py)."""

import logging
from collections.abc import Callable, Iterator
from typing import Any, Protocol, TypeVar

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.config import Settings
from jl_teacher.llm.capabilities import Capabilities, CapabilityMemory
from jl_teacher.llm.errors import InvalidRequestError, LLMError, UnusableAnswerError
from jl_teacher.llm.messages import Messages
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.llm.structured import extract_json, format_parameters, second_attempt
from jl_teacher.llm.transport import ApiTransport, Endpoint, blocked, connection_error, status_error
from jl_teacher.urls import COMPLETIONS_PATH, host

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

STREAM_END = "[DONE]"
REFUSED = Text("model.refused")
NOT_USABLE = Text("model.not_usable")
CUT_OFF = Text("model.cut_off")


class LLMClient(Protocol):
    """What the services need from a language model."""

    def parse(
        self, model: str, messages: Messages, schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Request a structured answer.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            schema: The structure of the answer.
            effort: The reasoning effort, None to leave it out.
            temperature: 0 for the most probable answer.

        Returns:
            The validated answer.

        Raises:
            LLMError: If the request fails or the answer is not usable.
        """

    def stream(self, model: str, messages: Messages, effort: str | None) -> Iterator[str]:
        """Request a text.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            effort: The reasoning effort, None to leave it out.

        Yields:
            The answer in pieces.

        Raises:
            LLMError: If the request fails, also in the middle of the answer.
        """


class _Content(BaseModel):
    content: str | None = None
    refusal: str | None = None


class _Choice(BaseModel):
    message: _Content = _Content()  # complete answer
    delta: _Content = _Content()  # piece of a streamed answer
    finish_reason: str | None = None


class _Completion(BaseModel):
    choices: list[_Choice] = []
    error: Any = None  # set when the API fails in the middle of a stream

    @property
    def first(self) -> _Choice:
        """The first choice; an empty one if the API sent none (e.g. usage chunks)."""
        return self.choices[0] if self.choices else _Choice()


def _effort(effort: str | None, capabilities: Capabilities) -> dict[str, str]:
    """The parameter for the reasoning effort, left out if none is set or the model rejects it."""
    return {"reasoning_effort": effort} if effort and effort not in capabilities.rejected_efforts else {}


def llm_endpoint(settings: Settings) -> Endpoint:
    """The endpoint for the language model.

    Args:
        settings: The settings of the app.

    Returns:
        The endpoint of the chosen provider with its key and time limit.
    """
    provider = PROVIDERS[settings.llm_provider]
    label = host(settings.llm_base_url) if settings.llm_provider == "other" else str(provider.label)
    headers = provider.headers(settings.llm_api_key)
    return Endpoint(label, settings.llm_base_url, headers, provider.time_limit, provider.capabilities)


class OpenAICompatibleClient:
    """Chat Completions API of a provider. It leaves out optional parameters that the model rejects."""

    def __init__(
        self,
        endpoint: Endpoint,
        transport: httpx2.BaseTransport | None = None,
        memory: CapabilityMemory | None = None,
    ):
        """`memory` can be shared by several clients, so that a new one does not have to find out everything again."""
        self._transport = ApiTransport(endpoint, transport)
        self._endpoint = endpoint
        self._label = endpoint.label
        self._memory = memory or CapabilityMemory()

    def _request(
        self, model: str, payload: Callable[[Capabilities], dict[str, Any]], deadline: float, stream: bool = False
    ) -> tuple[httpx2.Response, Capabilities]:
        """Send the payload, again without a parameter as long as the API rejects one. Raises LLMError."""
        capabilities = known = self._memory.get(self._endpoint.base_url, model) or self._endpoint.capabilities
        while True:
            body = {"model": model, **payload(capabilities)}
            try:
                response = self._transport.request("POST", COMPLETIONS_PATH, body, stream=stream, deadline=deadline)
            except InvalidRequestError as exc:
                weaker = capabilities.without_rejected(body, exc.body)
                if weaker is None:
                    raise
                capabilities = weaker
                logger.warning("%s request is repeated for model %s with %s", self._label, model, capabilities)
                continue
            if capabilities != known:
                self._memory.set(self._endpoint.base_url, model, capabilities)
            return response, capabilities

    def _check(self, choice: _Choice, model: str) -> None:
        """Raise LLMError if the model did not finish its answer."""
        if choice.finish_reason == "content_filter":
            text = blocked(self._label)
        elif choice.message.refusal or choice.delta.refusal:
            text = REFUSED
        elif choice.finish_reason == "length":
            text = CUT_OFF
        else:
            return
        logger.error("%s did not finish the answer (model %s, reason %s)", self._label, model, choice.finish_reason)
        raise LLMError(text)

    def parse(
        self, model: str, messages: Messages, schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Request a structured answer, see `LLMClient.parse`.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            schema: The structure of the answer.
            effort: The reasoning effort, None to leave it out.
            temperature: Left out for models that reject it.

        Returns:
            The validated answer.

        Raises:
            LLMError: If the request fails or the answer is not usable.
        """

        def _payload(capabilities: Capabilities) -> dict[str, Any]:
            parameters = format_parameters(messages, schema, capabilities.answer_format)
            if capabilities.temperature:
                parameters["temperature"] = temperature
            return parameters | _effort(effort, capabilities)

        deadline = self._transport.deadline()
        is_repeated = False
        while True:
            response, capabilities = self._request(model, _payload, deadline)
            answer = self._answer(response, model)
            try:
                return schema.model_validate_json(extract_json(answer, capabilities.answer_format))
            except ValidationError as exc:
                logger.warning("%s returned no usable structured answer (model %s): %s", self._label, model, exc)
                if is_repeated or capabilities.answer_format == "json_schema":
                    raise UnusableAnswerError(NOT_USABLE) from exc
                messages = second_attempt(messages, answer, exc)
                is_repeated = True

    def _answer(self, response: httpx2.Response, model: str) -> str:
        try:
            choice = _Completion.model_validate_json(response.content).first
        except ValidationError as exc:
            logger.error("%s returned no completion (model %s): %s", self._label, model, exc)
            raise UnusableAnswerError(NOT_USABLE) from exc
        self._check(choice, model)
        return choice.message.content or ""

    def stream(self, model: str, messages: Messages, effort: str | None) -> Iterator[str]:
        """Request a text, see `LLMClient.stream`.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            effort: The reasoning effort, None to leave it out.

        Yields:
            The answer in pieces.

        Raises:
            LLMError: If the request fails, also in the middle of the answer.
        """

        def _payload(capabilities: Capabilities) -> dict[str, Any]:
            return {"messages": messages, "stream": True} | _effort(effort, capabilities)

        response, _ = self._request(model, _payload, self._transport.deadline(), stream=True)
        try:
            for event in httpx2.EventSource(response):
                if event.data == STREAM_END:
                    return
                chunk = _Completion.model_validate_json(event.data)
                if chunk.error:
                    logger.error("%s failed during the stream (model %s): %s", self._label, model, chunk.error)
                    raise status_error(self._label, None)
                if chunk.first.delta.content:
                    yield chunk.first.delta.content
                self._check(chunk.first, model)
        except (httpx2.HTTPError, ValidationError) as exc:
            logger.error("%s stream broke off (model %s): %s", self._label, model, exc)
            raise connection_error(self._label, exc) from exc
        finally:
            response.close()
