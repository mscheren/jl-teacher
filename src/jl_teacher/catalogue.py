"""The texts of the interface, one JSON file per language in `locales/`."""

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

LOCALES_DIR = Path(__file__).with_name("locales")
DEFAULT_LANGUAGE = "en"
PLACEHOLDER = re.compile(r"\{(\w+)\}", re.ASCII)  # like \w in JavaScript
WITHOUT_PLURAL = frozenset({"ja", "ko", "zh"})  # languages with the same text for every number
ZERO_IS_ONE = frozenset({"fr", "pt"})  # languages that use the form `one` for 0

# A text, or its plural forms `one` and `other`. Two "|" enclose a part that is marked up, for example as a link.
type Entry = str | Mapping[str, str]


@dataclass(frozen=True, init=False)
class Text:
    """A text of the interface that is translated when it is shown. As a string it is in the default language.

    Attributes:
        key: The key in the files.
        values: The values for the placeholders.
    """

    key: str
    values: Mapping[str, object]

    def __init__(self, key: str, /, **values: object):
        object.__setattr__(self, "key", key)
        object.__setattr__(self, "values", values)

    def __str__(self) -> str:
        return catalogue().render(self)


class Japanese(str):
    """A text for the learner that is Japanese in every language of the interface."""

    __slots__ = ()


type UserText = Text | Japanese


class UserError(Exception):
    """An error with a text for users. As a string, for example in the log, it is in the default language."""

    def __init__(self, text: UserText):
        """`text` must not contain secrets."""
        super().__init__(text)
        self.text = text

    def __str__(self) -> str:
        return str(self.text)


class InvalidValueError(UserError, ValueError):
    """A value that a user entered is not valid. Pydantic reports it like every ValueError of a validator."""


class Catalogue:
    """The texts in one language."""

    def __init__(self, language: str, entries: Mapping[str, Entry], fallback: Mapping[str, Entry]):
        """Create it from the content of the files.

        Args:
            language: The code of the language.
            entries: The texts by their key.
            fallback: The texts for keys that `entries` lacks.
        """
        self.language = language
        self._entries = entries
        self._fallback = fallback

    @property
    def entries(self) -> dict[str, Entry]:
        """All texts by their key, in the default language if this one lacks a text."""
        return {**self._fallback, **self._entries}

    def text(self, key: str, /, **values: object) -> str:
        """A text of the interface.

        Args:
            key: The key in the files, for example `menu.open`.
            **values: The values for the placeholders. `count` selects the plural form.

        Returns:
            The text, in the default language if this one lacks it.

        Raises:
            KeyError: If the key does not exist in any of them, or if a value is missing.
        """
        entry = self._entries.get(key)
        if entry is None:
            logger.warning("The language %s lacks the text %s", self.language, key)
            entry = self._fallback[key]
        if not isinstance(entry, str):
            is_one = values["count"] == 1 or (values["count"] == 0 and self.language in ZERO_IS_ONE)
            entry = entry["one" if is_one else "other"]
        return PLACEHOLDER.sub(lambda match: str(values[match[1]]), entry)

    def render(self, text: UserText) -> str:
        """The words to show for a text.

        Args:
            text: A text of the interface, or one that is always Japanese.

        Returns:
            The text in this language, see `text()`. A Japanese one is not changed.
        """
        return self.text(text.key, **text.values) if isinstance(text, Text) else str(text)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """The object of a JSON file. Raises a ValueError if a key is repeated."""
    content: dict[str, Any] = {}
    for key, value in pairs:
        if key in content:
            raise ValueError(f"The key {key} is repeated")
        content[key] = value
    return content


def read_entries(path: Path) -> dict[str, Entry]:
    """Read the file of a language.

    Args:
        path: The JSON file.

    Returns:
        The texts by their key.

    Raises:
        FileNotFoundError: If there is no such file.
        ValueError: If it is not valid or repeats a key.
    """
    entries: dict[str, Entry] = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    return entries


@cache
def catalogue(language: str = DEFAULT_LANGUAGE) -> Catalogue:
    """The texts in a language.

    Args:
        language: The code of a language that has a file.

    Returns:
        The catalogue, which is read only once.

    Raises:
        FileNotFoundError: If the language does not exist.
    """
    fallback = read_entries(LOCALES_DIR / f"{DEFAULT_LANGUAGE}.json")
    return Catalogue(language, read_entries(LOCALES_DIR / f"{language}.json"), fallback)


@cache
def languages() -> dict[str, str]:
    """The languages of the interface.

    Returns:
        By their code how each language calls itself.
    """
    codes = sorted(path.stem for path in LOCALES_DIR.glob("*.json"))
    return {code: catalogue(code).render(Text("language.name")) for code in codes}


def supported_language(code: str) -> str:
    """The language of the interface that fits a device.

    Args:
        code: The language of the device, for example `de`.

    Returns:
        The same language, or the default one if there is no file for it.
    """
    return code if code in languages() else DEFAULT_LANGUAGE
