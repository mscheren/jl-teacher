"""The languages in which the model writes."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial

from jl_teacher.catalogue import DEFAULT_LANGUAGE, Text, catalogue
from jl_teacher.kana import is_japanese_text, without_quotes
from jl_teacher.levels import LevelProfile

# Languages whose texts contain characters of their own. An answer in English is recognized by their absence.
SCRIPTS = {"ko": re.compile(r"[\uac00-\ud7af]"), "zh": re.compile(r"[\u4e00-\u9fff]")}
CLEAR_KANA_SHARE = 0.3  # a Chinese explanation can quote particles without quotation marks
MIN_LETTERS = 15  # shorter texts can be a Japanese word or sentence that was asked for


@dataclass(frozen=True)
class OutputLanguage:
    """A language for texts of the model.

    Attributes:
        name: The English name, as used in the prompts.
        address: The words that address the learner, as used in the prompts.
        accepts: Whether a text can be in this language. Languages with Latin letters are not told apart.
        has_kanji: Whether texts contain the characters without quoting Japanese. True for Chinese and Japanese.
        script: Finds a character that every text contains, None for languages with Latin letters.
    """

    name: str
    address: str
    accepts: Callable[[str], bool]
    has_kanji: bool = False
    script: re.Pattern[str] | None = None


def is_plausible(code: str, text: str) -> bool:
    """Whether a text can be in a language other than Japanese.

    Args:
        code: The code of the language.
        text: The text of the model.

    Returns:
        False if it is empty or obviously in another language.
    """
    rest = without_quotes(text)
    if sum(map(str.isalpha, rest)) < MIN_LETTERS:
        return bool(text.strip())
    return not is_japanese_text(rest, CLEAR_KANA_SHARE) and (
        code not in SCRIPTS or SCRIPTS[code].search(rest) is not None
    )


def _output_language(code: str, accepts: Callable[[str], bool]) -> OutputLanguage:
    """A language with the names and the form of address of its catalogue."""
    render = catalogue(code).render
    name, address = render(Text("language.prompt_name")), render(Text("language.prompt_address"))
    return OutputLanguage(name, address, accepts, code in ("ja", "zh"), SCRIPTS.get(code))


JAPANESE = _output_language("ja", is_japanese_text)


@cache
def interface_language(code: str = DEFAULT_LANGUAGE) -> OutputLanguage:
    """A language of the interface for texts of the model.

    Args:
        code: The code of the language, see `catalogue.languages`.

    Returns:
        The language with its name for prompts.
    """
    if code == "ja":
        return JAPANESE
    return _output_language(code, partial(is_plausible, code))


@dataclass(frozen=True)
class LanguagePolicy:
    """Decides which kind of text is in which language. The prompts of `Assistant` receive it as `languages`.

    Attributes:
        japanese: What the learner studies: definitions, examples and conversations.
        explanation: Explanations of mistakes and answers to questions about them.
        interface: Titles and the learning focus, in the language of the interface.
        translation: Translations of Japanese sentences, None if the learner gets none.
    """

    japanese: OutputLanguage = JAPANESE
    explanation: OutputLanguage = JAPANESE
    interface: OutputLanguage = interface_language()
    translation: OutputLanguage | None = None


def language_policy(level: LevelProfile, code: str) -> LanguagePolicy:
    """The languages for a learner.

    Args:
        level: The level of the learner.
        code: The language of the interface.

    Returns:
        The policy, whose explanations are in Japanese only if the learner can read them.
    """
    interface = interface_language(code)
    return LanguagePolicy(
        explanation=JAPANESE if level.explains_in_japanese else interface,
        interface=interface,
        translation=interface if level.help == "translation" and interface != JAPANESE else None,
    )
