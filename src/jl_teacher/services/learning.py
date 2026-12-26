"""Learning focus: turns the recent sessions into a few points to practise."""

import hashlib
import json
import logging
import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import islice
from typing import Any

from jl_teacher.config import Settings
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.prompts.learning import FOCUS_GOAL, FOCUS_SYSTEM
from jl_teacher.llm.schemas.learning import LearningFocus
from jl_teacher.repository.focus import FocusPoint, FocusReport, NewReport, get_report, latest_report, save_report
from jl_teacher.repository.learning import Mistake, SessionFacts, recent_facts
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.titles import clean_title

logger = logging.getLogger(__name__)

MAX_LENGTH = 12_000  # characters of all sessions in the request
MAX_SESSION_LENGTH = 3_000  # so that a long session does not displace all others
MAX_TEXT_LENGTH = 400
MAX_NOTIFICATION_LENGTH = 200
UNUSABLE = "The model returned no usable learning focus."


@dataclass(frozen=True)
class FocusOptions:
    """What the focus is made of and how it is written."""

    days: int = 7
    sessions: int = 20
    kinds: tuple[Kind, ...] = tuple(Kind)
    points: int = 3
    language: str = "English"
    goal: str = ""


def _cut(text: str, length: int = MAX_TEXT_LENGTH) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def _session_json(facts: SessionFacts) -> str:
    """A session for the request, without its oldest content if it is too long."""
    lists: dict[str, list[Any]] = {
        "mistakes": [{name: _cut(str(value)) for name, value in mistake.items()} for mistake in facts["mistakes"]],
        "texts": [_cut(text) for text in facts["texts"]],
        "questions": [_cut(text) for text in facts["questions"]],
    }
    start = {"session": facts["session"], "function": facts["function"], "context": _cut(facts["context"])}
    while True:
        text = json.dumps(start | {name: items for name, items in lists.items() if items}, ensure_ascii=False)
        if len(text) <= MAX_SESSION_LENGTH:
            return text
        max(lists.values(), key=lambda items: len(str(items))).pop(0)


def _messages(facts: Sequence[SessionFacts], options: FocusOptions) -> list[dict[str, str]]:
    """The request with as many sessions as fit in."""
    sessions: list[str] = []
    length = 0
    for text in map(_session_json, facts):
        length += len(text) + 2
        if length > MAX_LENGTH:
            break
        sessions.append(text)
    points = "one point" if options.points == 1 else f"{options.points} points"
    goal = FOCUS_GOAL.format(goal=options.goal) if options.goal else ""
    system = FOCUS_SYSTEM.format(points=points, language=options.language, goal=goal)
    return [{"role": "system", "content": system}, {"role": "user", "content": "[" + ",\n".join(sessions) + "]"}]


def _points(answer: LearningFocus, facts: Sequence[SessionFacts], limit: int) -> list[FocusPoint]:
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
    return points[:limit]


def _model_report(
    llm: LLMClient, settings: Settings, messages: list[dict[str, str]], facts: Sequence[SessionFacts], limit: int
) -> tuple[str, str, list[FocusPoint]]:
    """Title, notification and points from the model. Raises LLMError if there is no usable answer."""
    answer = llm.parse(settings.model_chat, messages, LearningFocus, settings.reasoning_effort_chat)
    points = _points(answer, facts, limit)
    if not points:
        logger.error("The learning focus contains no usable points (%s)", settings.model_chat)
        raise LLMError(UNUSABLE)
    topics = ", ".join(point["topic"] for point in points)
    notification = _cut(answer.notification, MAX_NOTIFICATION_LENGTH) or _cut(topics, MAX_NOTIFICATION_LENGTH)
    return clean_title(answer.title) or clean_title(topics) or topics, notification, points


def _local_report(facts: Sequence[SessionFacts], options: FocusOptions) -> tuple[str, str, list[FocusPoint]]:
    """Title, notification and points without the model: the most frequent mistakes, then the latest sessions."""
    sources: dict[tuple[str, str], list[int]] = {}
    examples: dict[tuple[str, str], Mistake] = {}
    counts: Counter[tuple[str, str]] = Counter()
    for session in facts:
        for mistake in session["mistakes"]:
            key = mistake["original"], mistake["corrected"]
            counts[key] += 1
            examples.setdefault(key, mistake)
            sources.setdefault(key, []).append(session["session"])
    points: list[FocusPoint] = [
        {
            "topic": f"{original or '-'} → {corrected or '-'}",
            "reason": examples[original, corrected]["explanation"],
            "example": "",
            "exercise": "",
            "sessions": list(dict.fromkeys(sources[original, corrected])),
        }
        for (original, corrected), _ in counts.most_common(options.points)
    ]
    others = [session for session in facts if not session["mistakes"]]
    for session in others[: options.points - len(points)]:
        points.append(
            {"topic": session["name"], "reason": "", "example": "", "exercise": "", "sessions": [session["session"]]}
        )
    sessions = "1 session" if len(facts) == 1 else f"{len(facts)} sessions"
    days = "day" if options.days == 1 else f"{options.days} days"
    topics = ", ".join(point["topic"] for point in points)
    return f"{sessions} in the last {days}", _cut(f"Review: {topics}", MAX_NOTIFICATION_LENGTH), points


def create_focus(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, options: FocusOptions
) -> FocusReport | None:
    """Create a report about the recent sessions with one request to the model. The caller commits.

    If the request fails, the app makes a simpler report itself. A later call for the same sessions replaces it.

    Returns:
        The report. The last one if the model has already seen the same content, None if there are no sessions.
    """
    since = (datetime.now(UTC) - timedelta(days=options.days)).strftime("%Y-%m-%d %H:%M:%S")
    facts = list(islice(recent_facts(conn, since, options.kinds), options.sessions))
    if not facts:
        return None
    messages = _messages(facts, options)
    facts_hash = hashlib.sha256(json.dumps(messages).encode()).hexdigest()
    last = latest_report(conn)
    is_same = last is not None and last["facts_hash"] == facts_hash
    if last and is_same and last["source"] == "model":
        return last
    report: NewReport = {
        "since": since,
        "title": "",
        "notification": "",
        "result": {"points": [], "problem": ""},
        "source": "model",
        "facts_hash": facts_hash,
    }
    try:
        title, notification, points = _model_report(llm, settings, messages, facts, options.points)
    except LLMError as exc:
        logger.warning("Learning focus without the model: %s", exc)
        title, notification, points = _local_report(facts, options)
        report["source"], report["result"]["problem"] = "local", str(exc)
    report["title"], report["notification"], report["result"]["points"] = title, notification, points
    return get_report(conn, save_report(conn, report, last["id"] if last and is_same else None))
