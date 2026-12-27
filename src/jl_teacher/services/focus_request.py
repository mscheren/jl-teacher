"""The request for the learning focus: which sessions it contains and how much of each."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from itertools import islice
from typing import Any, NamedTuple

from jl_teacher.llm.prompts.learning import FOCUS_GOAL, FOCUS_SYSTEM, FOCUS_WORDS
from jl_teacher.repository.learning import SessionFacts, recent_facts
from jl_teacher.repository.sessions import Kind
from jl_teacher.settings_store import FocusSettings

MAX_TEXT_LENGTH = 400


class Share(NamedTuple):
    """How much of the request a group of sessions can take, so that no group displaces another one."""

    characters: int
    per_session: int


SESSIONS = Share(12_000, 3_000)
LOOKUPS = Share(3_000, 600)
MAX_LOOKUPS = 20


class FocusRequest(NamedTuple):
    """The messages for the model and the sessions that they are about."""

    messages: list[dict[str, str]]
    facts: list[SessionFacts]


def cut(text: str, length: int = MAX_TEXT_LENGTH) -> str:
    """The text in one line, with an ellipsis if it is too long."""
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def _session_json(facts: SessionFacts, max_length: int) -> str:
    """A session for the request, without its oldest content if it is too long."""
    lists: dict[str, list[Any]] = {
        "mistakes": [{name: cut(str(value)) for name, value in mistake.items()} for mistake in facts["mistakes"]],
        "texts": [cut(text) for text in facts["texts"]],
        "questions": [cut(text) for text in facts["questions"]],
    }
    start: dict[str, Any] = {"session": facts["session"], "function": facts["function"]}
    if facts["context"]:
        start["context"] = cut(facts["context"])
    if word := facts["word"]:
        start["word"] = {name: cut(str(value), 100) for name, value in word.items()}
    while True:
        text = json.dumps(start | {name: items for name, items in lists.items() if items}, ensure_ascii=False)
        if len(text) <= max_length or not any(lists.values()):
            return text
        max(lists.values(), key=lambda items: len(str(items))).pop(0)


def _fitting(facts: Iterable[SessionFacts], share: Share) -> list[str]:
    """As many sessions as fit into the share."""
    sessions: list[str] = []
    length = 0
    for session in facts:
        text = _session_json(session, share.per_session)
        length += len(text) + 2
        if length > share.characters:
            break
        sessions.append(text)
    return sessions


def _system(options: FocusSettings, has_words: bool) -> str:
    points = "one point" if options.points == 1 else f"{options.points} points"
    goal = FOCUS_GOAL.format(goal=options.goal) if options.goal else ""
    words = FOCUS_WORDS.format(points=points) if has_words else ""
    return FOCUS_SYSTEM.format(points=points, language=options.language, words=words, goal=goal)


def focus_request(conn: sqlite3.Connection, options: FocusSettings, since: str) -> FocusRequest:
    """The request for the sessions since a time (UTC, as in the database). `facts` is empty if there are none."""
    others: Sequence[Kind] = [kind for kind in options.kinds if kind != Kind.DICTIONARY]
    lookups: Sequence[Kind] = [kind for kind in options.kinds if kind == Kind.DICTIONARY]
    sessions = list(islice(recent_facts(conn, since, others), options.max_sessions))
    words = list(islice(recent_facts(conn, since, lookups), MAX_LOOKUPS))
    content = "[" + ",\n".join(_fitting(sessions, SESSIONS) + _fitting(words, LOOKUPS)) + "]"
    messages = [{"role": "system", "content": _system(options, bool(words))}, {"role": "user", "content": content}]
    return FocusRequest(messages, sessions + words)
