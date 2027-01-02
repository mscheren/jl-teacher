"""Learning focus: turns the recent sessions into a few points to practise."""

import hashlib
import logging
import sqlite3
import threading
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from jl_teacher.catalogue import Catalogue, Text, catalogue
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository.focus import FocusPoint, FocusReport, NewReport, get_report, latest_report, save_report
from jl_teacher.repository.learning import Mistake, SessionFacts
from jl_teacher.services.focus_answer import MAX_NOTIFICATION_LENGTH, model_report, selected
from jl_teacher.services.focus_impressions import stored_point
from jl_teacher.services.focus_points import mistake_point, named_point, word_point
from jl_teacher.services.focus_request import focus_request
from jl_teacher.services.focus_state import with_uids
from jl_teacher.services.titles import shorten
from jl_teacher.settings_store import FocusSettings

logger = logging.getLogger(__name__)

CREATION_LOCK = threading.Lock()  # held until the commit, so that nothing is requested twice at the same time


def _local_title(texts: Catalogue, sessions: int, impressions: int, days: int) -> str:
    """For example "3 sessions in the last 7 days, 1 impression"."""
    parts: list[Text] = []
    if sessions:
        parts.append(Text("focus.period", count=days, sessions=texts.render(Text("storage.sessions", count=sessions))))
    if impressions:
        parts.append(Text("focus.impressions", count=impressions))
    return ", ".join(map(texts.render, parts))


def _local_report(
    texts: Catalogue, facts: Sequence[SessionFacts], options: FocusSettings
) -> tuple[str, str, list[FocusPoint]]:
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
    points = selected(points, impressions, options.points)
    others = [session for session in facts if not session["mistakes"] and not session["impression"]]
    for session in others[: options.points - len(points)]:
        points.append(word_point(session["session"], session["word"]) if session["word"] else named_point(session))
    topics = ", ".join(point["topic"] for point in points)
    return (
        _local_title(texts, len(facts) - len(impressions), len(impressions), options.days),
        shorten(texts.render(Text("focus.review", topics=topics)), MAX_NOTIFICATION_LENGTH),
        points,
    )


def create_focus(conn: sqlite3.Connection, assistant: Assistant) -> FocusReport | None:
    """Create a report about the recent sessions with one request to the model.

    The caller holds CREATION_LOCK and commits.
    If the request fails, the app makes a simpler report itself. A later call for the same sessions replaces it.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.

    Returns:
        The report. The last one if the model has already seen the same content and no impression waits. None without
        content.
    """
    options, texts = assistant.settings.focus, catalogue(assistant.settings.language)
    since = (datetime.now(UTC) - timedelta(days=options.days)).strftime("%Y-%m-%d %H:%M:%S")
    request = focus_request(conn, assistant, since)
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
        title, notification, points = model_report(assistant, request, options.points)
    except LLMError as exc:
        logger.warning("Learning focus without the model: %s", exc)
        title, notification, points = _local_report(texts, facts, options)
        report["source"], report["result"]["problem"] = "local", texts.render(exc.text)
    if not is_same or (last and last["source"] == "model"):
        last = None  # is kept
    report["title"], report["notification"] = title, notification
    report["result"]["points"] = with_uids(points, last)
    return get_report(conn, save_report(conn, report, last["id"] if last else None))
