"""Learning focus: turns the recent sessions into a few points to practise."""

import hashlib
import logging
import sqlite3
import threading
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from jl_teacher.config import Settings
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.learning import LearningFocus
from jl_teacher.repository.focus import FocusPoint, FocusReport, NewReport, get_report, latest_report, save_report
from jl_teacher.repository.learning import Mistake, SessionFacts
from jl_teacher.services.focus_impressions import impression_points, impressions_of, stored_point
from jl_teacher.services.focus_points import checked_points, is_safe_summary, mistake_point, named_point, word_point
from jl_teacher.services.focus_request import cut, focus_request
from jl_teacher.services.titles import clean_title
from jl_teacher.settings_store import FocusSettings

logger = logging.getLogger(__name__)

MAX_NOTIFICATION_LENGTH = 200
CREATION_LOCK = threading.Lock()  # held until the commit, so that nothing is requested twice at the same time
UNUSABLE = "The model returned no usable learning focus."


def _points(answer: LearningFocus, facts: Sequence[SessionFacts]) -> list[FocusPoint]:
    """The complete points of an answer with the sessions that exist."""
    known = {session["session"] for session in facts}
    points: list[FocusPoint] = [
        {
            "topic": point.topic.strip(),
            "reason": point.reason.strip(),
            "example": point.example.strip(),
            "exercise": point.exercise.strip(),
            "sessions": [number for number in dict.fromkeys(point.sessions) if number in known],
        }
        for point in answer.points
        if point.topic.strip() and point.reason.strip()
    ]
    return checked_points(points, answer.words, facts)


def _selected(points: Sequence[FocusPoint], impressions: Sequence[FocusPoint], limit: int) -> list[FocusPoint]:
    """As many points as wanted. One place is reserved for the impressions."""
    others = points[: limit - 1] if impressions else points[:limit]
    return [*others, *impressions[: limit - len(others)]]


def _model_report(
    llm: LLMClient, settings: Settings, messages: list[dict[str, str]], facts: Sequence[SessionFacts], limit: int
) -> tuple[str, str, list[FocusPoint]]:
    """Title, notification and points from the model. Raises LLMError if there is no usable answer."""
    answer = llm.parse(settings.model_focus, messages, LearningFocus, settings.reasoning_effort_focus)
    others, impressions = _points(answer, facts), impression_points(answer.impressions, impressions_of(facts))
    points = _selected(others, impressions, limit)
    if not points:
        logger.error("The learning focus contains no usable points (%s)", settings.model_focus)
        raise LLMError(UNUSABLE)
    topics = ", ".join(point["topic"] for point in points)
    title, notification = (
        text if is_safe_summary(text, [*others, *impressions], facts) else ""
        for text in (answer.title, answer.notification)
    )
    return (
        clean_title(title) or clean_title(topics) or topics,
        cut(notification or topics, MAX_NOTIFICATION_LENGTH),
        points,
    )


def _local_title(sessions: int, impressions: int, days: int) -> str:
    """For example "3 sessions in the last 7 days, 1 impression"."""
    period = "day" if days == 1 else f"{days} days"
    parts = [
        f"{sessions} session{'' if sessions == 1 else 's'} in the last {period}" if sessions else "",
        f"{impressions} impression{'' if impressions == 1 else 's'}" if impressions else "",
    ]
    return ", ".join(filter(None, parts))


def _local_report(facts: Sequence[SessionFacts], options: FocusSettings) -> tuple[str, str, list[FocusPoint]]:
    """Title, notification and points without the model: frequent mistakes, impressions and the latest sessions."""
    sources: dict[tuple[str, str], list[int]] = {}
    examples: dict[tuple[str, str], Mistake] = {}
    counts: Counter[tuple[str, str]] = Counter()
    for session in facts:
        for mistake in session["mistakes"]:
            key = mistake["original"], mistake["corrected"]
            counts[key] += 1
            examples.setdefault(key, mistake)
            sources.setdefault(key, []).append(session["session"])
    points = [mistake_point(examples[key], sources[key]) for key, _ in counts.most_common(options.points)]
    impressions = [stored_point(item, item["impression"]) for item in facts if item["impression"]]
    points = _selected(points, impressions, options.points)
    others = [session for session in facts if not session["mistakes"] and not session["impression"]]
    for session in others[: options.points - len(points)]:
        points.append(word_point(session["session"], session["word"]) if session["word"] else named_point(session))
    topics = ", ".join(point["topic"] for point in points)
    return (
        _local_title(len(facts) - len(impressions), len(impressions), options.days),
        cut(f"Review: {topics}", MAX_NOTIFICATION_LENGTH),
        points,
    )


def create_focus(conn: sqlite3.Connection, llm: LLMClient, settings: Settings) -> FocusReport | None:
    """Create a report about the recent sessions with one request to the model.

    The caller holds CREATION_LOCK and commits.
    If the request fails, the app makes a simpler report itself. A later call for the same sessions replaces it.

    Returns:
        The report. The last one if the model has already seen the same content and no impression waits. None
        without content.
    """
    options = settings.focus
    since = (datetime.now(UTC) - timedelta(days=options.days)).strftime("%Y-%m-%d %H:%M:%S")
    request = focus_request(conn, options, since)
    facts = request.facts
    if not facts:
        return None
    facts_hash = hashlib.sha256(request.basis.encode()).hexdigest()
    last = latest_report(conn)
    is_same = last is not None and last["facts_hash"] == facts_hash
    if last and is_same and last["source"] == "model" and not request.offered:
        return last
    report: NewReport = {
        "since": since,
        "title": "",
        "notification": "",
        "result": {"points": [], "problem": ""},
        "source": "model",
        "facts_hash": facts_hash,
        "offered": request.offered,
    }
    try:
        title, notification, points = _model_report(llm, settings, request.messages, facts, options.points)
    except LLMError as exc:
        logger.warning("Learning focus without the model: %s", exc)
        title, notification, points = _local_report(facts, options)
        report["source"], report["result"]["problem"] = "local", str(exc)
    report["title"], report["notification"], report["result"]["points"] = title, notification, points
    return get_report(
        conn, save_report(conn, report, last["id"] if last and is_same and last["source"] == "local" else None)
    )
