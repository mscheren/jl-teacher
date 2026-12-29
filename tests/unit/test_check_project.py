"""Checks between files: scripts/check_project.py, check_android.py and dictionary_checks.py."""

from typing import Protocol

import pytest

from jl_teacher.catalogue import Entry
from jl_teacher.config import ConfigError
from scripts import dictionary_checks
from scripts.build_dictionary import Page, write
from scripts.catalogue_checks import catalogue_problems, form_problems, language_problems
from scripts.check_android import protocol_problems
from scripts.check_project import env_example_problems, main, prompt_problems, requirement_problems
from scripts.dictionary_checks import data_problems


def test_names_in_the_env_example():
    problems = list(env_example_problems({"LLM_API_KEY": "", "UNKNOWN": "x"}))
    assert ".env.example lacks DB_PATH" in problems
    assert ".env.example contains the unknown name UNKNOWN" in problems
    assert not [problem for problem in problems if "LLM_API_KEY" in problem]
    with pytest.raises(ConfigError, match="DB_PATH"):
        list(env_example_problems({"DB_PATH": ""}))


def test_versions_for_android():
    lock = {
        "package": [
            {"name": "jl-teacher", "version": "1", "dependencies": [{"name": "flask"}, {"name": "pydantic"}]},
            {"name": "flask", "version": "3.1"},
            {"name": "pydantic", "version": "2.9"},
        ]
    }
    assert not list(requirement_problems(lock, "# comment\nflask==3.1\npydantic==2.9 ; sys_platform != 'x'\n"))
    assert list(requirement_problems(lock, "flask==3.0\nother==1\n")) == [
        "android/requirements.txt has flask 3.0, uv.lock has 3.1",
        "android/requirements.txt has other 1, uv.lock has None",
        "android/requirements.txt lacks pydantic",
    ]


def test_names_of_prompts(tmp_path):
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "a.j2").write_text('{% include "part.j2" %}', encoding="utf-8")
    (prompts / "old.j2").write_text("Text", encoding="utf-8")
    (prompts / "level.j2").write_text("Text", encoding="utf-8")
    (tmp_path / "code.py").write_text(
        'render_prompt("a")\nrender_prompt(\n    "new/b", x=1)\nTask(prompt="new/c", retry="new/d")\n', encoding="utf-8"
    )
    assert list(prompt_problems(prompts, tmp_path, ["level.j2"])) == [
        "The prompt new/b does not exist",
        "The prompt new/c does not exist",
        "The prompt new/d does not exist",
        "The prompt part does not exist",
        "The prompt old is not used",
    ]


class _Example(Protocol):
    def get(self, name: str) -> str: ...

    def set(self, name: str, value: str) -> None: ...

    def clear(self) -> None: ...


def test_functions_of_a_kotlin_class():
    code = "class A {\n    fun get(name: String): String\n    fun set(name: String) {\n"
    assert list(protocol_problems("A.kt", code, _Example)) == [
        "A.kt: set has another number of parameters than in Python",
        "A.kt lacks the function clear",
    ]


def test_new_data_of_the_dictionary(tmp_path, monkeypatch):
    path = tmp_path / "new.db"
    write({"傘": Page({("雨を防ぐもの。", "", ""): None}, {}), "靴": Page({("shoes", "", ""): None}, {})}, path)
    monkeypatch.setattr(dictionary_checks, "MIN_DEFINITIONS", 3)
    monkeypatch.setattr(dictionary_checks, "EXPECTED", (("傘", "", "雨"), ("靴", "", "足"), ("猫", "", "")))
    monkeypatch.setattr(dictionary_checks, "HOMOPHONES", (("傘", ""), ("犬", "")))
    assert list(data_problems(path)) == [
        "Only 2 definitions",
        "Not Japanese: shoes",
        "Other definition of 靴: shoes",
        "Other definition of 猫: None",
        "Definition of a homophone for 傘",
    ]


@pytest.mark.parametrize(("problems", "code"), [([], 0), (["A problem"], 1)])
def test_exit_code(monkeypatch, capsys, problems, code):
    monkeypatch.setattr("scripts.check_project.CHECKS", (lambda: iter(problems),))
    assert main() == code
    assert ("A problem" in capsys.readouterr().out) == bool(problems)


def test_languages_have_the_same_texts():
    default: dict[str, Entry] = {
        "a": "A",
        "b": "{x} of {y}",
        "c": {"one": "a day", "other": "{count} days"},
        "d": "a |link|",
    }
    assert not list(language_problems("de", {**default, "b": "{y}: {x}"}, default))
    assert list(
        language_problems("de", {"a": " ", "b": "{x}", "c": "{count} Tage", "d": "a link", "e": "E"}, default)
    ) == [
        "de.json contains the unknown key e",
        "de.json has other placeholders for b",
        "de.json has other plural forms for c",
        "de.json has other separators for d",
    ]
    assert list(language_problems("de", {}, {"a": "A"})) == ["de.json lacks a"]


def test_languages_without_plural_have_one_text():
    default: dict[str, Entry] = {"a": {"one": "a day", "other": "{count} days"}}
    assert not list(language_problems("ja", {"a": "{count}日"}, default))
    assert list(language_problems("ja", {"a": "日"}, default)) == ["ja.json has other placeholders for a"]
    assert list(form_problems("ja", default)) == ["ja.json has wrong plural forms for a"]


def test_unusable_texts():
    entries: dict[str, Entry] = {"a": " ", "b": "a |link", "c": {"other": "days"}, "d": "a |link| and |b|"}
    assert list(form_problems("en", entries)) == [
        "en.json has an empty text for a",
        "en.json has a wrong number of separators for b",
        "en.json has wrong plural forms for c",
    ]


def test_keys_of_texts(tmp_path):
    (tmp_path / "en.json").write_text('{"a": "A", "b": "B", "c": "C", "x.y": "D"}', encoding="utf-8")
    (tmp_path / "page.js").write_text('t("x.y"); field("x.z");', encoding="utf-8")
    (tmp_path / "page.html").write_text("""{{ t("a") }} {{ label('b') }} {{ t("d", x=1) }}""", encoding="utf-8")
    assert list(catalogue_problems(tmp_path, tmp_path)) == [
        "The text d does not exist",
        "The text c is not used",
    ]


def test_texts_in_the_code(tmp_path):
    content = '{"a": "A {x}", "b": {"one": "{count} day", "other": "{count} days"}}'
    (tmp_path / "en.json").write_text(content, encoding="utf-8")
    code = (
        'Text("a", x=1)\nText("a")\nText("a", x=1, y=2)\nText(\n    "b", count=1\n)\nText("b")\nText(name)\nText("c")\n'
    )
    (tmp_path / "module.py").write_text(code, encoding="utf-8")
    assert list(catalogue_problems(tmp_path, tmp_path)) == [
        "module.py:2 has other values than the text a",
        "module.py:3 has other values than the text a",
        "module.py:7 has other values than the text b",
        "module.py:8 has no constant key",
        "The text c does not exist",
    ]
