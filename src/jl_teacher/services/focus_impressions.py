"""The points of a learning focus about impressions. Topic and example are always in Japanese."""

import re
import unicodedata
from collections.abc import Mapping, Sequence

from jl_teacher.kana import (
    contains_chinese,
    contains_foreign_letters,
    contains_japanese,
    contains_kanji,
    is_kana,
    quoted_japanese,
)
from jl_teacher.llm.language import JAPANESE, OutputLanguage
from jl_teacher.llm.schemas.focus import ImpressionPoint, SolvedImpression
from jl_teacher.repository.focus import FocusPoint
from jl_teacher.repository.learning import ImpressionFacts, SessionFacts

LATIN_WORDS = re.compile(r"[A-Za-zÀ-ɏ]+")
PUNCTUATION = re.compile(r"[\s、。，．・！？!?,.「」『』（）()]+")
JAPANESE_RUN = re.compile(r"[ぁ-ゖァ-ヺー々〆\u3400-\u9fff\uf900-\ufaff]+")
KATAKANA_WORD = re.compile(r"[ァ-ヺー]{3,}")
MIN_QUOTE_LENGTH = 4  # characters in Hiragana that identify an impression

Impressions = Mapping[int, SessionFacts]  # by session


def impressions_of(facts: Sequence[SessionFacts]) -> Impressions:
    """The sessions that are impressions.

    Args:
        facts: What the learner did, by session.

    Returns:
        The impressions by session.
    """
    return {session["session"]: session for session in facts if session["impression"]}


def stored_point(facts: SessionFacts, impression: ImpressionFacts) -> FocusPoint:
    """A point with the stored content of an impression.

    Args:
        facts: The session of the impression.
        impression: Its content.

    Returns:
        The point, whose reason can be empty.
    """
    text = impression["text"] if impression["text"] != facts["name"] else ""
    return {
        "topic": facts["name"],
        "reason": impression["content"] or text,
        "example": "",
        "exercise": "",
        "sessions": [facts["session"]],
    }


def is_quoted(text: str, topic: str, impression: ImpressionFacts) -> bool:
    """Whether a text quotes an impression.

    Args:
        text: The text to check.
        topic: The topic of the text.
        impression: The impression.

    Returns:
        True if the text contains a phrase of it, or if the topic is a part of it.
    """
    source = unicodedata.normalize("NFKC", impression["text"])
    text, topic = (unicodedata.normalize("NFKC", value) for value in (text, topic))
    phrases = (phrase for phrase in PUNCTUATION.split(source) if contains_japanese(phrase))
    japanese = quoted_japanese(text)
    if any(
        phrase in (text if any(map(is_kana, phrase)) else japanese)
        and (len(phrase) >= MIN_QUOTE_LENGTH or contains_kanji(phrase) or KATAKANA_WORD.search(phrase))
        for phrase in phrases
    ):
        return True
    return any(
        run in source and ((len(run) >= 2 and contains_kanji(run)) or KATAKANA_WORD.search(run) is not None)
        for run in JAPANESE_RUN.findall(quoted_japanese(topic))
    )


def _japanese(text: str, sources: Sequence[ImpressionFacts]) -> str:
    """The text, empty if it contains other languages. Foreign words that are part of the impressions are allowed."""
    stored = unicodedata.normalize("NFKC", " ".join(f"{source['text']} {source['content']}" for source in sources))
    known = set(LATIN_WORDS.findall(stored))
    normalized = unicodedata.normalize("NFKC", text)
    rest = LATIN_WORDS.sub(lambda match: "" if match[0] in known else match[0], normalized)
    is_japanese = contains_japanese(rest) and not contains_foreign_letters(rest) and not contains_chinese(rest)
    return text.strip() if is_japanese else ""


def _explained(text: str, sources: Sequence[ImpressionFacts], language: OutputLanguage) -> str:
    """The text, empty if it is in the wrong language."""
    if language == JAPANESE:
        return _japanese(text, sources)
    return text.strip() if language.accepts(text) else ""


def impression_points(
    answer: Sequence[ImpressionPoint], impressions: Impressions, language: OutputLanguage
) -> list[FocusPoint]:
    """The points of the model. Texts in the wrong language are replaced by the stored content or left out.

    A point that explains nothing is dropped, so that the impression is offered again.

    Args:
        answer: The points of the model.
        impressions: The impressions by session.
        language: The language of reasons and exercises.

    Returns:
        The points in the same order.
    """
    points: list[FocusPoint] = []
    for point in answer:
        used = [number for number in dict.fromkeys(point.sessions) if number in impressions]
        sources = [impression for number in used if (impression := impressions[number]["impression"])]
        if not sources:
            continue
        stored = stored_point(impressions[used[0]], sources[0])
        reason = _explained(point.reason, sources, language)
        checked: FocusPoint = {
            "topic": _japanese(point.topic, sources) or stored["topic"],
            "reason": reason if language.accepts(reason) else stored["reason"],
            "example": _japanese(point.example, sources),
            "exercise": _explained(point.exercise, sources, language),
            "sessions": used,
        }
        solution = _explained(point.solution, sources, language) if isinstance(point, SolvedImpression) else ""
        if solution and checked["exercise"]:
            checked["solution"] = solution
        if checked["reason"] or checked["example"] or checked["exercise"]:
            points.append(checked)
    return points
