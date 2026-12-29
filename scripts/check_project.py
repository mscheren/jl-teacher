"""Check that files which depend on each other fit together."""

import logging
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from jl_teacher import level_kanji
from jl_teacher.catalogue import LOCALES_DIR
from jl_teacher.config import PROJECT_ROOT, settings_from_mapping
from jl_teacher.dictionary.definitions import DEFINITIONS_PATH
from jl_teacher.levels import PROFILES
from jl_teacher.llm.templates import PROMPTS_DIR, SUFFIX
from scripts.catalogue_checks import catalogue_problems
from scripts.check_android import android_problems
from scripts.dictionary_checks import data_problems
from scripts.export_android_requirements import OVERRIDES, TARGET

_PROMPT = re.compile(r'(?:render_prompt\(\s*|\bprompt=|\bretry=)"([^"]+)"')
_PART = re.compile(r'{% (?:extends|include) "([^"]+)" %}')
_SECTION = re.compile(r"{% set (\w+)")


class _Recorder(dict[str, str]):
    """Setting values that record which names are read."""

    def __init__(self, values: dict[str, str]):
        super().__init__(values)
        self.names: set[str] = set()

    def get(self, key: str, default: Any = None) -> Any:
        """Remember the key, see `dict.get`.

        Args:
            key: The key.
            default: Returned without the key.

        Returns:
            The value.
        """
        self.names.add(key)
        return super().get(key, default)


def env_example_problems(example: dict[str, str]) -> Iterator[str]:
    """Differences between the names in .env.example and the ones that the app reads.

    Args:
        example: Names and values of the file.

    Yields:
        One line per name.

    Raises:
        ConfigError: If the app rejects a value of the example.
    """
    recorder = _Recorder(example)
    settings_from_mapping(recorder)
    yield from (f".env.example lacks {name}" for name in sorted(recorder.names - example.keys()))
    yield from (f".env.example contains the unknown name {name}" for name in sorted(example.keys() - recorder.names))


def requirement_problems(lock: dict[str, Any], requirements: str) -> Iterator[str]:
    """Differences between uv.lock and the versions for the Android app.

    Args:
        lock: Content of uv.lock.
        requirements: Content of android/requirements.txt.

    Yields:
        One line per package.
    """
    versions = {package["name"]: package["version"] for package in lock["package"]} | OVERRIDES
    root = next(package for package in lock["package"] if package["name"] == "jl-teacher")
    lines = [line for line in requirements.splitlines() if not line.startswith("#")]
    pinned = dict(line.split(" ;")[0].split("==") for line in lines)
    for name, version in pinned.items():
        if versions.get(name) != version:
            yield f"android/requirements.txt has {name} {version}, uv.lock has {versions.get(name)}"
    for name in sorted({dependency["name"] for dependency in root["dependencies"]} - pinned.keys()):
        yield f"android/requirements.txt lacks {name}"


def prompt_problems(folder: Path, code: Path, imported: Collection[str] = ()) -> Iterator[str]:
    """Differences between the templates of the prompts and the ones that are used.

    Args:
        folder: The folder with the templates.
        code: The folder with the Python code, which contains the names as text.
        imported: Files of the templates whose names are not in the code.

    Yields:
        One line per template.
    """
    files = {path.relative_to(folder).with_suffix("").as_posix(): path for path in folder.rglob(f"*{SUFFIX}")}
    used = {name for path in code.rglob("*.py") for name in _PROMPT.findall(path.read_text(encoding="utf-8"))}
    used |= {name.removesuffix(SUFFIX) for name in imported}
    for path in files.values():
        used |= {name.removesuffix(SUFFIX) for name in _PART.findall(path.read_text(encoding="utf-8"))}
    yield from (f"The prompt {name} does not exist" for name in sorted(used - files.keys()))
    yield from (f"The prompt {name} is not used" for name in sorted(files.keys() - used))


def _levels() -> Iterator[str]:
    kanji = Counter(level_kanji.N5 + level_kanji.N4 + level_kanji.N3)
    yield from (f"The Kanji {char} has several levels" for char, count in kanji.items() if count > 1)
    templates = [PROMPTS_DIR / profile.template for profile in PROFILES.values()]
    sections = {path: set(_SECTION.findall(path.read_text(encoding="utf-8"))) for path in templates}
    for path, names in sections.items():
        if missing := set().union(*sections.values()) - names:
            yield f"{path.name} lacks {', '.join(sorted(missing))}"


def _prompts() -> Iterator[str]:
    return prompt_problems(PROMPTS_DIR, PROMPTS_DIR.parents[1], [profile.template for profile in PROFILES.values()])


def _env_example() -> Iterator[str]:
    values = dotenv_values(PROJECT_ROOT / ".env.example")
    return env_example_problems({name: value or "" for name, value in values.items()})


def _requirements() -> Iterator[str]:
    lock = tomllib.loads((PROJECT_ROOT / "uv.lock").read_text(encoding="utf-8"))
    return requirement_problems(lock, TARGET.read_text(encoding="utf-8"))


def _catalogue() -> Iterator[str]:
    return catalogue_problems(LOCALES_DIR, LOCALES_DIR.parent)


def _dictionary() -> Iterator[str]:
    return data_problems(DEFINITIONS_PATH)


CHECKS: tuple[Callable[[], Iterator[str]], ...] = (
    _env_example,
    _requirements,
    _levels,
    _prompts,
    _catalogue,
    _dictionary,
    android_problems,
)


def main() -> int:
    """Run all checks and print the problems.

    Returns:
        Exit code: 0 if there are none, otherwise 1.
    """
    problems = [problem for check in CHECKS for problem in check()]
    print("\n".join(problems) or "No problems found.")
    return 1 if problems else 0


if __name__ == "__main__":
    logging.disable(logging.INFO)  # messages of the app, which is started for a check
    sys.exit(main())
