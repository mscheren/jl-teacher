from dataclasses import replace

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.llm import assistant as module
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import language_policy
from jl_teacher.llm.messages import model_answer, system, user
from jl_teacher.llm.schemas.base import StrictSchema
from tests.errors import raises
from tests.fakes import with_models


class Answer(StrictSchema):
    text: str


TASK = Task(prompt="rules", function="correction", schema=Answer, retry="retry", temperature=0.3)
MESSAGES = [user("Hi")]


class Client:
    """Returns the answers in turn and records the arguments."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def parse(self, model, messages, schema, effort, *, temperature=0):
        self.calls.append((model, messages, schema, effort, temperature))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Answer(text=answer)

    def stream(self, model, messages, effort):
        self.calls.append((model, messages, effort))
        yield from self.answers


def _render(name, *, languages=None, level=None, learner=None, **values):
    del languages, level, learner
    return f"{name} {values}"


@pytest.fixture(autouse=True)
def prompts(monkeypatch):
    monkeypatch.setattr(module, "render_prompt", _render)


@pytest.fixture
def create(settings):
    """`create(*answers)` returns the assistant and its client."""

    def create_assistant(*answers):
        client = Client(*answers)
        options = {"model": "m", "effort": "high"}
        return Assistant(client, with_models(settings, correction=options, chat={"model": "c", "effort": None})), client

    return create_assistant


def _review(answer: Answer) -> Review[str]:
    """`<score> <result> <problem>`, for example `2 good` or `1 fair wrong`. The result `-` is not usable."""
    score, result, *problem = answer.text.split()
    return Review(None if result == "-" else result, problem[0] if problem else None, int(score))


def test_request(create):
    assistant, client = create("a", "b")
    assert assistant.ask(TASK, MESSAGES, goal="x").text == "a"
    assert client.calls == [("m", [system("rules {'goal': 'x'}"), *MESSAGES], Answer, "high", 0.3)]
    assistant.ask(Task(prompt="rules", function="correction", schema=Answer, has_effort=False), MESSAGES)
    assert client.calls[1][3:] == (None, 0)


@pytest.mark.parametrize(
    ("first", "second", "result"),
    [
        ("2 first problem", "3 second", "second"),
        ("2 first problem", "2 second problem", "second"),
        ("2 first problem", "1 second problem", "first"),
        ("0 first problem", "0 - problem", "first"),
        ("0 - problem", "0 second problem", "second"),
        ("0 - problem", "0 - problem", None),
        ("2 first problem", LLMError(Text("model.unavailable", provider="Example")), "first"),
    ],
)
def test_second_answer(create, first, second, result):
    assistant, client = create(second)
    assert assistant.checked(TASK, MESSAGES, Answer(text=first), _review, goal="x") == result
    ((_, messages, *_),) = client.calls
    report = user("retry {'problem': 'problem'}")
    assert messages == [
        system("rules {'goal': 'x'}"),
        *MESSAGES,
        model_answer(Answer(text=first).model_dump_json()),
        report,
    ]


def test_accepted_answer_is_not_requested_again(create):
    assistant, client = create()
    assert assistant.checked(TASK, MESSAGES, Answer(text="0 first"), _review) == "first"
    assert client.calls == []


def test_failed_second_request_without_a_usable_answer(create):
    assistant, _ = create(LLMError(Text("model.unavailable", provider="Example")))
    with raises(LLMError, "model.unavailable"):
        assistant.checked(TASK, MESSAGES, Answer(text="0 - problem"), _review)


def test_task_without_a_template_for_the_second_request(create):
    assistant, _ = create()
    with pytest.raises(ValueError, match="rules"):
        assistant.checked(Task("rules", "chat", Answer), MESSAGES, Answer(text="0 first"), _review)


def test_prompts_get_the_level_and_the_languages(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(module, "render_prompt", lambda name, **values: calls.append((name, values)) or "")
    settings = replace(settings, level="N5", language="de")
    Assistant(Client(), settings).render("rules", goal="x")
    languages = language_policy(settings.profile, "de")
    assert calls == [
        ("rules", {"languages": languages, "level": settings.profile, "learner": settings.learner, "goal": "x"})
    ]


def test_stream(create):
    assistant, client = create("a", "b")
    assert list(assistant.stream("rules", "chat", MESSAGES, goal="x")) == ["a", "b"]
    assert client.calls == [("c", [system("rules {'goal': 'x'}"), *MESSAGES], None)]
