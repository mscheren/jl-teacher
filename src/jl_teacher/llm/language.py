"""The languages in which the model writes."""

from collections.abc import Callable
from dataclasses import dataclass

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
ENGLISH = OutputLanguage("English", _has_text)


@dataclass(frozen=True)
class LanguagePolicy:
    """Decides which kind of text is in which language. The prompts of `Assistant` receive it as `languages`.

    Attributes:
        japanese: What the learner studies: definitions, examples and conversations.
        explanation: Explanations of mistakes and answers to questions about them.
        interface: Texts that belong to the interface, for example titles.
    """

    japanese: OutputLanguage = JAPANESE
    explanation: OutputLanguage = JAPANESE
    interface: OutputLanguage = ENGLISH
