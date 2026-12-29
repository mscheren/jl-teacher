"""Send the samples from evaluation_samples.py to the model and compare the answers with the expected results.

uv run python -m scripts.evaluate_prompts                  # only shows the number of requests
uv run python -m scripts.evaluate_prompts --yes            # settings from .env
uv run python -m scripts.evaluate_prompts --function correction --model gemini-3.5-flash-lite --effort low --yes

The requests count towards the quota of the API key. Nothing is stored in the database of the app.
"""

import argparse
import dataclasses
import logging
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, NamedTuple, TypeVar

from pydantic import BaseModel

from jl_teacher.catalogue import DEFAULT_LANGUAGE, languages
from jl_teacher.config import REASONING_EFFORTS, ConfigError, Settings, load_settings
from jl_teacher.levels import DEFAULT_LEVEL, LEVELS, Level
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.client import LLMClient, OpenAICompatibleClient, llm_endpoint
from jl_teacher.llm.errors import LLMError, QuotaError
from jl_teacher.llm.messages import Messages
from jl_teacher.settings_store import ModelFunction
from scripts.evaluation_checks import (
    check_chat,
    check_conversation,
    check_correction,
    check_focus,
    check_image,
    check_lookup,
    check_photo,
    check_suggestions,
    check_summary,
)
from scripts.evaluation_samples import (
    CHATS,
    CONVERSATIONS,
    CORRECTIONS,
    FOCUSES,
    IMAGES,
    LOOKUPS,
    PHOTOS,
    SUGGESTIONS,
    SUMMARIES,
)

T = TypeVar("T", bound=BaseModel)

NO_EFFORT = "off"


class TimedClient:
    """Passes the requests on to another client and records the seconds of each one in `seconds`."""

    def __init__(self, llm: LLMClient):
        self._llm = llm
        self.seconds: list[float] = []

    def parse(
        self, model: str, messages: Messages, schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        """Request a structured answer, see `LLMClient.parse`.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            schema: The structure of the answer.
            effort: The reasoning effort, None to leave it out.
            temperature: 0 for the most probable answer.

        Returns:
            The validated answer.
        """
        start = time.monotonic()
        try:
            return self._llm.parse(model, messages, schema, effort, temperature=temperature)
        finally:
            self.seconds.append(time.monotonic() - start)

    def stream(self, model: str, messages: Messages, effort: str | None) -> Iterator[str]:
        """Request a text, see `LLMClient.stream`.

        Args:
            model: The id of the model.
            messages: The conversation including the system message.
            effort: The reasoning effort, None to leave it out.

        Yields:
            The answer in pieces.
        """
        start = time.monotonic()
        try:
            yield from self._llm.stream(model, messages, effort)
        finally:
            self.seconds.append(time.monotonic() - start)


class Function(NamedTuple):
    """A function of the app with its samples.

    Attributes:
        max_requests: The most requests that a sample takes.
        setting: The function whose model and reasoning effort are used.
    """

    samples: Sequence[Any]
    check: Callable[[Assistant, Any], str | None]
    max_requests: int
    setting: ModelFunction


FUNCTIONS = {
    "correction": Function(CORRECTIONS, check_correction, 2, "correction"),
    "recognition": Function(IMAGES, check_image, 1, "recognition"),
    "conversation": Function(CONVERSATIONS, check_conversation, 2, "conversation"),
    "suggestions": Function(SUGGESTIONS, check_suggestions, 2, "conversation"),
    "summary": Function(SUMMARIES, check_summary, 2, "conversation"),
    "focus": Function(FOCUSES, check_focus, 1, "focus"),
    "photo": Function(PHOTOS, check_photo, 1, "recognition"),
    "lookup": Function(LOOKUPS, check_lookup, 2, "chat"),
    "chat": Function(CHATS, check_chat, 2, "chat"),
}


def check_names(functions: Mapping[str, Function]) -> None:
    """Check that the rows of the result can be distinguished.

    Args:
        functions: The functions by name.

    Raises:
        ValueError: If two samples have the same name.
    """
    names = [sample.name for function in functions.values() for sample in function.samples]
    if repeated := {name for name in names if names.count(name) > 1}:
        raise ValueError(f"Names of several samples: {', '.join(sorted(repeated))}")


check_names(FUNCTIONS)


class Outcome(NamedTuple):
    """Result of one sample. `reason` is None if it passed."""

    function: str
    sample: str
    seconds: list[float]
    reason: str | None


def evaluate(llm: LLMClient, settings: Settings, functions: Sequence[str], repeat: int) -> Iterator[Outcome]:
    """Send the samples, one after another. Ends early after the quota is exhausted.

    Args:
        llm: The client for the requests.
        settings: Contains model, reasoning effort, language and level.
        functions: Names from FUNCTIONS.
        repeat: Runs per sample.

    Yields:
        The outcome of every run.
    """
    for name in functions:
        function = FUNCTIONS[name]
        for sample in function.samples:
            for _ in range(repeat):
                client = TimedClient(llm)
                is_exhausted = False
                try:
                    reason = function.check(Assistant(client, settings), sample)
                except LLMError as exc:
                    reason, is_exhausted = str(exc), isinstance(exc, QuotaError)
                yield Outcome(name, sample.name, client.seconds, reason)
                if is_exhausted:
                    return


def with_options(settings: Settings, model: str | None, effort: str | None, language: str, level: Level) -> Settings:
    """The settings with the options of the command line.

    Args:
        settings: The ones from .env.
        model: Replaces all models. None: no change.
        effort: Replaces the reasoning effort, NO_EFFORT for none. None: no change.
        language: The language of the interface.
        level: The level of the learner.

    Returns:
        The changed settings.
    """
    models = {}
    for name, options in settings.models.items():
        if effort:
            options = options._replace(effort=None if effort == NO_EFFORT else effort)
        models[name] = options._replace(model=model or options.model)
    return dataclasses.replace(settings, models=models, language=language, level=level)


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line.

    Args:
        argv: The arguments, by default the ones of the process.

    Returns:
        The options.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--function", choices=FUNCTIONS, help="evaluate only this function (default: all)")
    parser.add_argument("--model", help="model (default: from .env)")
    parser.add_argument("--effort", choices=(*REASONING_EFFORTS, NO_EFFORT), help="reasoning (default: from .env)")
    parser.add_argument(
        "--language",
        choices=languages(),
        default=DEFAULT_LANGUAGE,
        help="language of titles and learning focus, at N5 and N4 also of explanations and translations",
    )
    parser.add_argument("--level", choices=LEVELS, default=DEFAULT_LEVEL, help="level of the learner")
    parser.add_argument("--repeat", type=_positive, default=1, help="runs per sample (default: 1)")
    parser.add_argument("--yes", action="store_true", help="send the requests")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, llm: LLMClient | None = None) -> int:
    """Run the evaluation and print the table.

    Args:
        argv: Command line, by default the one of the process.
        llm: Replaces the client for the endpoint in the settings.

    Returns:
        Exit code: 0 if all samples passed, 1 if not, 2 if the configuration is invalid.
    """
    args = parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    try:
        settings = with_options(load_settings(), args.model, args.effort, args.language, args.level)
    except ConfigError as exc:
        print(f"Invalid configuration: {exc}", file=sys.stderr)
        return 2
    functions = [args.function] if args.function else list(FUNCTIONS)
    for name in functions:
        options = settings.models[FUNCTIONS[name].setting]
        print(f"{name}: {options.model}, reasoning {options.effort or NO_EFFORT}")
    total = args.repeat * sum(len(FUNCTIONS[name].samples) for name in functions)
    most = args.repeat * sum(len(FUNCTIONS[name].samples) * FUNCTIONS[name].max_requests for name in functions)
    print(f"{total} samples, {total} to {most} requests (more if the API is overloaded)")
    if not args.yes:
        print("Nothing sent. Add --yes to start.")
        return 0
    if llm is None and not settings.llm_api_key:
        print("Invalid configuration: LLM_API_KEY is not set (see .env.example)", file=sys.stderr)
        return 2

    print(f"\n{'Function':<13} {'Sample':<21} {'Result':<7} {'Requests':>8} {'s/request':>9}  Reason")
    outcomes = []
    for outcome in evaluate(llm or OpenAICompatibleClient(llm_endpoint(settings)), settings, functions, args.repeat):
        outcomes.append(outcome)
        count = len(outcome.seconds)
        average = sum(outcome.seconds) / count if count else 0
        result = "failed" if outcome.reason else "passed"
        row = f"{outcome.function:<13} {outcome.sample:<21} {result:<7} {count:>8} {average:>9.1f}"
        print(f"{row}  {outcome.reason or ''}".rstrip(), flush=True)
    passed = sum(outcome.reason is None for outcome in outcomes)
    print(f"\n{passed} of {len(outcomes)} passed, {sum(len(outcome.seconds) for outcome in outcomes)} requests")
    if len(outcomes) < total:
        print(f"Stopped because the quota is exhausted, {total - len(outcomes)} samples not evaluated.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
