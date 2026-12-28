"""The languages in which the model writes."""

from collections.abc import Callable
from dataclasses import dataclass

from jl_teacher.catalogue import DEFAULT_LANGUAGE, Text, catalogue
from jl_teacher.kana import is_japanese_text


@dataclass(frozen=True)
class OutputLanguage:
    """A language for texts of the model.

    Attributes:
        name: The English name, as used in the prompts.
        accepts: Whether a text can be in this language. Only Japanese is recognized, other languages accept any text.
    """

    name: str
    accepts: Callable[[str], bool]


def _has_text(text: str) -> bool:
    return bool(text.strip())


JAPANESE = OutputLanguage("Japanese", is_japanese_text)


def interface_language(code: str = DEFAULT_LANGUAGE) -> OutputLanguage:
    """A language of the interface for texts of the model.

    Args:
        code: The code of the language, see `catalogue.languages`.

    Returns:
        The language with its name for prompts.
    """
    return OutputLanguage(catalogue(code).render(Text("language.prompt_name")), _has_text)


@dataclass(frozen=True)
class LanguagePolicy:
    """Decides which kind of text is in which language. The prompts of `Assistant` receive it as `languages`.

    Attributes:
        japanese: What the learner studies: definitions, examples and conversations.
        explanation: Explanations of mistakes and answers to questions about them.
        interface: Titles and the learning focus, in the language of the interface.
    """

    japanese: OutputLanguage = JAPANESE
    explanation: OutputLanguage = JAPANESE
    interface: OutputLanguage = interface_language()
