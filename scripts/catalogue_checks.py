"""Checks for the texts of the interface: languages and uses fit together."""

import ast
import re
from collections.abc import Iterator, Mapping
from pathlib import Path

from jl_teacher.catalogue import DEFAULT_LANGUAGE, PLACEHOLDER, WITHOUT_PLURAL, Entry, read_entries

_LITERAL = re.compile(r"""(["'])([a-z]+\.[a-z_]+)\1""")
_USE = re.compile(r"""\b(?:t|label)\((["'])([^"']+)\1""")


def _forms(entry: Entry) -> Mapping[str, str]:
    """The texts of an entry by their plural form, a single text has the form `text`."""
    return {"text": entry} if isinstance(entry, str) else entry


def form_problems(language: str, entries: Mapping[str, Entry]) -> Iterator[str]:
    """Texts that the app cannot use.

    Args:
        language: The code of the language.
        entries: Its texts.

    Yields:
        One line per text.
    """
    for key, entry in sorted(entries.items()):
        if not isinstance(entry, str) and (language in WITHOUT_PLURAL or entry.keys() != {"one", "other"}):
            yield f"{language}.json has wrong plural forms for {key}"
        for text in _forms(entry).values():
            if not text.strip():
                yield f"{language}.json has an empty text for {key}"
            if text.count("|") % 2:
                yield f"{language}.json has a wrong number of separators for {key}"


def language_problems(language: str, entries: Mapping[str, Entry], default: Mapping[str, Entry]) -> Iterator[str]:
    """Differences between a language and the default language.

    Args:
        language: The code of the language.
        entries: Its texts.
        default: The texts of the default language.

    Yields:
        One line per key.
    """
    yield from (f"{language}.json lacks {key}" for key in sorted(default.keys() - entries.keys()))
    yield from (f"{language}.json contains the unknown key {key}" for key in sorted(entries.keys() - default.keys()))
    for key in sorted(entries.keys() & default.keys()):
        entry = default[key]
        if language in WITHOUT_PLURAL and not isinstance(entry, str):
            entry = entry["other"]
        forms, expected = _forms(entries[key]), _forms(entry)
        if forms.keys() != expected.keys():
            yield f"{language}.json has other plural forms for {key}"
            continue
        for form, text in forms.items():
            if set(PLACEHOLDER.findall(text)) != set(PLACEHOLDER.findall(expected[form])):
                yield f"{language}.json has other placeholders for {key}"
            if text.count("|") != expected[form].count("|"):
                yield f"{language}.json has other separators for {key}"


def _python_uses(folder: Path) -> Iterator[tuple[str, ast.Call]]:
    """Every `Text(...)` in the Python files, with its place."""
    for path in sorted(folder.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Text":
                yield f"{path.relative_to(folder)}:{node.lineno}", node


def _key_problems(place: str, call: ast.Call, default: Mapping[str, Entry]) -> Iterator[str]:
    """Problems of one `Text(...)`: its key must be readable for this check, and its values must fit."""
    match call.args:
        case [ast.Constant(value=str(key))] if key in default:
            expected = {name for text in _forms(default[key]).values() for name in PLACEHOLDER.findall(text)}
            if not isinstance(default[key], str):
                expected.add("count")
            if {keyword.arg for keyword in call.keywords} != expected:
                yield f"{place} has other values than the text {key}"
        case [ast.Constant(value=str())]:
            pass  # reported as a text that does not exist
        case _:
            yield f"{place} has no constant key"


def catalogue_problems(folder: Path, code: Path) -> Iterator[str]:
    """Differences between the languages, and between the default language and the keys that are used.

    Args:
        folder: The folder with one file per language.
        code: The folder with the Python files, the templates and the scripts of the page.

    Yields:
        One line per problem.
    """
    default = read_entries(folder / f"{DEFAULT_LANGUAGE}.json")
    for path in sorted(folder.glob("*.json")):
        entries = read_entries(path)
        yield from form_problems(path.stem, entries)
        yield from language_problems(path.stem, entries, default)
    used = {key for path in code.rglob("*.html") for _, key in _USE.findall(path.read_text(encoding="utf-8"))}
    # TypeScript finds unknown keys in the scripts
    for path in code.rglob("*.js"):
        used |= default.keys() & {key for _, key in _LITERAL.findall(path.read_text(encoding="utf-8"))}
    for place, call in _python_uses(code):
        yield from _key_problems(place, call, default)
        used |= {arg.value for arg in call.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)}
    yield from (f"The text {key} does not exist" for key in sorted(used - default.keys()))
    yield from (f"The text {key} is not used" for key in sorted(default.keys() - used))
