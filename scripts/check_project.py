"""Check that files which depend on each other fit together."""

import logging
import sys
import tomllib
from collections.abc import Callable, Iterator
from typing import Any

from dotenv import dotenv_values

from jl_teacher.config import PROJECT_ROOT, settings_from_mapping
from jl_teacher.dictionary.definitions import DEFINITIONS_PATH
from scripts.check_android import android_problems
from scripts.dictionary_checks import data_problems
from scripts.export_android_requirements import OVERRIDES, TARGET

OLD_PREFIX = "GEMINI_"  # accepted, but not documented in .env.example


class _Recorder(dict[str, str]):
    """Setting values that record which names are read."""

    def __init__(self, values: dict[str, str]):
        super().__init__(values)
        self.names: set[str] = set()

    def get(self, key: str, default: Any = None) -> Any:
        """See `dict.get`."""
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
    used = {name for name in recorder.names if not name.startswith(OLD_PREFIX)}
    yield from (f".env.example lacks {name}" for name in sorted(used - example.keys()))
    yield from (f".env.example contains the unknown name {name}" for name in sorted(example.keys() - used))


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


def _env_example() -> Iterator[str]:
    values = dotenv_values(PROJECT_ROOT / ".env.example")
    return env_example_problems({name: value or "" for name, value in values.items()})


def _requirements() -> Iterator[str]:
    lock = tomllib.loads((PROJECT_ROOT / "uv.lock").read_text(encoding="utf-8"))
    return requirement_problems(lock, TARGET.read_text(encoding="utf-8"))


def _dictionary() -> Iterator[str]:
    return data_problems(DEFINITIONS_PATH)


CHECKS: tuple[Callable[[], Iterator[str]], ...] = (_env_example, _requirements, _dictionary, android_problems)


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
