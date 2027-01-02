"""Requests of the functions: the prompt, the model settings of the user, and a second request if an answer fails."""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple

from pydantic import BaseModel

from jl_teacher.config import Settings
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import language_policy
from jl_teacher.llm.messages import Messages, model_answer, system, user
from jl_teacher.llm.templates import render_prompt
from jl_teacher.settings_store import ModelFunction

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Task[T: BaseModel]:
    """A kind of request with a structured answer.

    Attributes:
        prompt: Name of the template for the system message.
        function: The function whose model settings apply.
        schema: The structure of the answer.
        retry: Name of the template that reports a problem (`problem`) to the model. Needed for `Assistant.checked`.
        temperature: 0 for the most probable answer.
        has_effort: False: the reasoning effort of the function is not sent.
    """

    prompt: str
    function: ModelFunction
    schema: type[T]
    retry: str = ""
    temperature: float = 0
    has_effort: bool = True


class Review[R](NamedTuple):
    """The assessment of an answer.

    Attributes:
        result: What the app uses, None if the answer is not usable.
        problem: Reported to the model, which then answers again. None: the answer is accepted.
        score: How reliable the result is, compared with the one of another answer.
    """

    result: R | None
    problem: str | None = None
    score: int = 0


class Assistant:
    """Sends the requests of the functions with the settings of the user."""

    def __init__(self, llm: LLMClient, settings: Settings):
        """Create it for one runtime.

        Args:
            llm: The client that was created for `settings`.
            settings: The settings that apply.
        """
        self._llm = llm
        self.settings = settings
        self.level = settings.profile
        self.languages = language_policy(settings.profile, settings.language)

    def render(self, prompt: str, **values: Any) -> str:
        """The text of a prompt for the learner with their level and languages.

        Args:
            prompt: Name of the template.
            **values: The other values for the template.

        Returns:
            The text, see `render_prompt`.
        """
        learner = self.settings.learner
        return render_prompt(prompt, languages=self.languages, level=self.level, learner=learner, **values)

    def ask[T: BaseModel](self, task: Task[T], messages: Messages, **values: Any) -> T:
        """Send a request.

        Args:
            task: The kind of request.
            messages: The messages after the system message.
            **values: The values for the prompt.

        Returns:
            The answer, whose content is not checked.

        Raises:
            LLMError: If the request fails.
        """
        model, effort = self.settings.models[task.function]
        return self._llm.parse(
            model,
            [system(self.render(task.prompt, **values)), *messages],
            task.schema,
            effort if task.has_effort else None,
            temperature=task.temperature,
        )

    def checked[T: BaseModel, R](
        self, task: Task[T], messages: Messages, answer: T, review: Callable[[T], Review[R]], **values: Any
    ) -> R | None:
        """Review an answer of `ask` and request it once more if it has a problem.

        Args:
            task: As for `ask`.
            messages: As for `ask`.
            answer: The first answer.
            review: Assesses an answer.
            **values: As for `ask`.

        Returns:
            The result of the second answer if it is at least as reliable, otherwise the one of the first. None if both
            are not usable.

        Raises:
            LLMError: If the second request fails and the first answer is not usable.
            ValueError: If the task has no template for the second request.
        """
        if not task.retry:
            raise ValueError(f"The task {task.prompt} has no template for a second request")
        first = review(answer)
        if first.problem is None:
            return first.result
        logger.warning("%s requested again (score %d): %s", task.prompt, first.score, first.problem)
        report = user(render_prompt(task.retry, problem=first.problem))
        try:
            second = review(self.ask(task, [*messages, model_answer(answer.model_dump_json()), report], **values))
        except LLMError as exc:
            if first.result is None:
                raise
            logger.warning("%s: the first answer is used: %s", task.prompt, exc)
            return first.result
        if second.result is not None and second.score >= first.score:
            return second.result
        if first.result is None:
            logger.error("%s: no usable answer twice (%s)", task.prompt, self.settings.models[task.function].model)
        return first.result

    def stream(self, prompt: str, function: ModelFunction, messages: Messages, **values: Any) -> Iterator[str]:
        """Request a text.

        Args:
            prompt: Name of the template for the system message.
            function: The function whose model settings apply.
            messages: The messages after the system message.
            **values: The values for the prompt.

        Yields:
            The answer in pieces.

        Raises:
            LLMError: If the request fails, also in the middle of the answer.
        """
        model, effort = self.settings.models[function]
        yield from self._llm.stream(model, [system(self.render(prompt, **values)), *messages], effort)
