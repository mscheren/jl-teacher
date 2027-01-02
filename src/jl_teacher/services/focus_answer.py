"""The learning focus of the model: request, checks and the points for the report."""

import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import replace
from functools import partial
from itertools import islice
from typing import NamedTuple

from jl_teacher.catalogue import Text, catalogue
from jl_teacher.kana import is_japanese_text, is_only_japanese
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import JAPANESE, LanguagePolicy, OutputLanguage
from jl_teacher.llm.schemas.focus import ImpressionPoint, LearningFocus, LearningPoint, SolvedFocus, SolvedPoint
from jl_teacher.repository.focus import FocusPoint
from jl_teacher.repository.learning import SessionFacts
from jl_teacher.services.focus_impressions import impression_points, impressions_of
from jl_teacher.services.focus_points import checked_points, is_safe_summary
from jl_teacher.services.focus_request import REPORT, FocusRequest
from jl_teacher.services.level_check import kanji_problem
from jl_teacher.services.titles import clean_title, shorten

logger = logging.getLogger(__name__)

MAX_NOTIFICATION_LENGTH = 200
MAX_PROBLEMS = 5  # see _problems
# "session 7" in the languages of the interface
SESSION_NUMBER = re.compile(
    r"(?:\b(?:sessions?|sessione|sessioni|sessão|sessões|sesión|sesiones|séances?|sitzung(?:en|snummer)?)"
    r"|会话|セッション|세션)\s*(?:番号|编号|번호)?\s*"
    r"(?:(?:number|nummer|numéro|número|numero|no\.|nr\.?|n\.?[°º]|n\.|#)\s*)?(\d+)",
    re.IGNORECASE,
)
UNUSABLE = Text("focus.not_usable")


class FocusContent(NamedTuple):
    """The texts of a report."""

    title: str
    notification: str
    points: list[FocusPoint]


def _example(text: str) -> str:
    """An example without quotation marks around it, empty if it is not Japanese."""
    text = text.strip()
    if text.startswith("「") and text.find("」") == len(text) - 1:
        text = text[1:-1]
    return text if is_japanese_text(text) else ""


def _points(answer: LearningFocus, facts: Sequence[SessionFacts], languages: LanguagePolicy) -> list[FocusPoint]:
    """The complete points of an answer with the sessions that exist."""
    known = {session["session"] for session in facts}
    points: list[FocusPoint] = []
    for item in answer.points:
        if not (item.topic.strip() and item.reason.strip()):
            continue
        point: FocusPoint = {
            "topic": item.topic.strip(),
            "reason": item.reason.strip(),
            "example": _example(item.example),
            "exercise": item.exercise.strip(),
            "sessions": [number for number in dict.fromkeys(item.sessions) if number in known],
        }
        if isinstance(item, SolvedPoint) and point["exercise"] and (solution := item.solution.strip()):
            point["solution"] = solution
        points.append(point)
    return checked_points(points, answer.words, facts, languages)


def selected(points: Sequence[FocusPoint], impressions: Sequence[FocusPoint], limit: int) -> list[FocusPoint]:
    """As many points as wanted. One place is reserved for the impressions.

    Args:
        points: The other points, the most useful one first.
        impressions: The points about impressions.
        limit: The most points.

    Returns:
        The points for the report.
    """
    others = points[: limit - 1] if impressions else points[:limit]
    return [*others, *impressions[: limit - len(others)]]


def _texts(answer: LearningFocus, languages: LanguagePolicy) -> Iterator[tuple[list[str], OutputLanguage]]:
    """The texts of the report and of each entry with their language."""
    yield [answer.title, answer.notification], languages.interface
    entries: list[tuple[LearningPoint | ImpressionPoint, OutputLanguage]] = [
        *((point, languages.interface) for point in answer.points),
        *((point, languages.explanation) for point in answer.impressions),
    ]
    for entry, language in entries:
        yield [entry.example], JAPANESE
        yield [entry.topic, entry.reason, entry.exercise, getattr(entry, "solution", "")], language
    for word in answer.words:
        yield [word.exercise, getattr(word, "solution", "")], languages.explanation


def _problems(
    assistant: Assistant, request: FocusRequest, answer: LearningFocus, points: Sequence[FocusPoint]
) -> list[str]:
    """What the learner cannot use. Everything in the request is known to the learner."""
    problems, interface = [], assistant.languages.interface
    # Quotes make up a large part of short reasons, so other languages are only told apart from purely Japanese texts
    if any(is_only_japanese(point.reason) != (interface == JAPANESE) for point in answer.points):
        problems.append(f"every reason in points must be written in {interface.name}.")
    if any(point.example.strip() and not _example(point.example) for point in answer.points):
        problems.append("every example in points must be a Japanese sentence.")
    if assistant.level.has_solutions and any(point["exercise"] and not point.get("solution") for point in points):
        problems.append("every exercise needs a usable solution.")
    numbers = {str(session["session"]) for session in request.facts}
    shown = " ".join(text for texts, _ in _texts(answer, assistant.languages) for text in texts)
    if not numbers.isdisjoint(SESSION_NUMBER.findall(shown)):
        problems.append("the learner does not know the numbers of the sessions. Name them only in the field sessions.")
    source = "".join(str(message["content"]) for message in request.messages)
    unreadable = (
        kanji_problem(assistant.level, texts, source, language)
        for texts, language in _texts(answer, assistant.languages)
    )
    return [*problems, *islice(filter(None, unreadable), 1)]


def _says_nothing_new(notification: str, title: str) -> bool:
    """Whether a notification is empty or only repeats the title."""
    text = clean_title(notification.strip().rstrip("。！!")) or ""
    return text.casefold() in ("", title.casefold())


def _review(assistant: Assistant, request: FocusRequest, limit: int, answer: LearningFocus) -> Review[FocusContent]:
    """The usable content of an answer. A point counts more than all problems with the level."""
    facts, languages = request.facts, assistant.languages
    others = _points(answer, facts, languages)
    impressions = impression_points(answer.impressions, impressions_of(facts), languages.explanation)
    points = selected(others, impressions, limit)
    if not points:
        return Review(None, "it contains no usable point.", -MAX_PROBLEMS)
    topics = ", ".join(point["topic"] for point in points)
    title, notification = (
        text if languages.explanation != JAPANESE or is_safe_summary(text, [*others, *impressions], facts) else ""
        for text in (answer.title, answer.notification)
    )
    title = clean_title(title) or clean_title(topics) or topics
    if _says_nothing_new(notification, title):
        notification = catalogue(assistant.settings.language).render(Text("focus.review", topics=topics))
    content = FocusContent(title, shorten(notification, MAX_NOTIFICATION_LENGTH), points)
    problems = _problems(assistant, request, answer, points)
    # Impressions count more than all other points, because the learner expects them on the same day
    usefulness = len(points) + (limit if impressions else 0)
    return Review(content, " ".join(problems) or None, (MAX_PROBLEMS + 1) * usefulness - len(problems))


def model_report(assistant: Assistant, request: FocusRequest, limit: int) -> FocusContent:
    """Create the content of a report with the model.

    Args:
        assistant: Sends the requests to the model.
        request: The sessions.
        limit: The most points.

    Returns:
        Title, notification and points.

    Raises:
        LLMError: If there is no usable answer.
    """
    task: Task[LearningFocus] = replace(REPORT, schema=SolvedFocus) if assistant.level.has_solutions else REPORT
    answer = assistant.ask(task, request.messages, **request.values)
    review = partial(_review, assistant, request, limit)
    content = assistant.checked(task, request.messages, answer, review, **request.values)
    if content is None:
        logger.error("The learning focus contains no usable points (%s)", assistant.settings.models["focus"].model)
        raise LLMError(UNUSABLE)
    return content
