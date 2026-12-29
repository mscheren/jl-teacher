"""Checks whether the texts of the model fit the level of the learner."""

from collections.abc import Iterable

from jl_teacher.kana import is_only_japanese
from jl_teacher.levels import LevelProfile
from jl_teacher.llm.language import JAPANESE, LanguagePolicy, OutputLanguage


def kanji_problem(
    level: LevelProfile, texts: Iterable[str], source: str = "", language: OutputLanguage = JAPANESE
) -> str | None:
    """Look for Kanji that the learner cannot read.

    Args:
        level: The level of the learner.
        texts: The texts of the model, which are Japanese or quote Japanese words.
        source: Texts that the learner has already seen, whose Kanji are allowed.
        language: The language in which the texts are written. In Chinese ones, Japanese words cannot be told apart.

    Returns:
        The problem for the second request, None if there is none.
    """
    if level.kanji is None or (language.has_kanji and language != JAPANESE):
        return None
    unknown = level.kanji.unknown("".join(texts), source)
    if not unknown:
        return None
    return f"the learner cannot read these Kanji: {', '.join(unknown)}. Write the words with them completely in Kana."


def usable_translation(languages: LanguagePolicy, text: str) -> str:
    """Check a translation of the model.

    Args:
        languages: The languages for the learner.
        text: The translation.

    Returns:
        The translation, empty if it is missing, in another language or not wanted.
    """
    language = languages.translation
    # Short Japanese texts are accepted as quotes in explanations, but they are no translation
    if language is None or not language.accepts(text) or is_only_japanese(text):
        return ""
    if language.script and not language.script.search(text):
        return ""
    return text.strip()
