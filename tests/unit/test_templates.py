import pytest
from jinja2 import DictLoader, UndefinedError

from jl_teacher.levels import DEFAULT_LEVEL, PROFILES
from jl_teacher.llm import templates
from jl_teacher.llm.language import LanguagePolicy
from jl_teacher.llm.templates import render_prompt


@pytest.fixture
def prompts(monkeypatch) -> dict[str, str]:
    """The templates by name, instead of the shipped ones."""
    files: dict[str, str] = {}
    monkeypatch.setattr(templates, "_environment", templates._environment.overlay(loader=DictLoader(files)))
    return files


def test_values_are_inserted_as_text(prompts):
    prompts["a.j2"] = "Text: {{ text }}\n"
    text = "{{ 7 * 7 }} {% if x %} <b> & 「日本」\n"
    assert render_prompt("a", text=text) == f"Text: {text}"


def test_missing_value(prompts):
    prompts["a.j2"] = "{% if goal %}{{ goal }}{% endif %}"
    with pytest.raises(UndefinedError, match="goal"):
        render_prompt("a")


def test_tags_leave_no_empty_lines(prompts):
    prompts["part.j2"] = "- Rule 2\n"
    prompts["a.j2"] = (
        '- Rule 1\n{% include "part.j2" %}\n{% if more %}\n- Rule 3\n{% endif %}\nEnd {# one line #}\nof the text\n'
    )
    assert render_prompt("a", more=True) == "- Rule 1\n- Rule 2\n- Rule 3\nEnd of the text"
    assert render_prompt("a", more=False) == "- Rule 1\n- Rule 2\nEnd of the text"


def _focus(**changes) -> str:
    values = {"points": 3, "goal": "", "has_words": False, "has_impressions": False}
    return render_prompt("focus/report", level=PROFILES[DEFAULT_LEVEL], languages=LanguagePolicy(), **values | changes)


@pytest.mark.parametrize(
    ("changes", "part"),
    [
        ({"points": 1}, "Choose one point,"),
        ({"has_words": True}, "Looked-up words"),
        ({"has_impressions": True}, "Impressions (function"),
        ({"goal": "Speak {more}"}, "Speak {more}"),
    ],
)
def test_optional_parts_of_the_learning_focus(changes, part):
    assert part in _focus(**changes)
    assert part not in _focus()
