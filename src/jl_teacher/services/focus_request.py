"""The request for the learning focus: which sessions it contains and how much of each."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from itertools import islice
from typing import Any, NamedTuple

from jl_teacher.llm.messages import Messages, system, user
from jl_teacher.llm.prompts.learning import FOCUS_GOAL, FOCUS_IMPRESSIONS, FOCUS_SYSTEM, FOCUS_WORDS
from jl_teacher.repository.learning import SessionFacts, impression_facts, recent_facts
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.impressions import waiting_impressions
from jl_teacher.settings_store import FocusSettings

MAX_TEXT_LENGTH = 400


class Share(NamedTuple):
    """How much of the request a group of sessions can take, so that no group displaces another one."""

    characters: int
    per_session: int


SESSIONS = Share(12_000, 3_000)
LOOKUPS = Share(3_000, 600)
IMPRESSIONS = Share(4_000, 1_000)
MAX_LOOKUPS = 20
MAX_IMPRESSIONS = 10


class FocusRequest(NamedTuple):
    """The messages for the model and the sessions that they are about.

    Attributes:
        basis: The part of the messages that shows whether there is something new. Impressions are not part of it,
            because they leave the request after they were used.
        offered: The impressions in the messages, see `NewReport`.
    """

    messages: Messages
    facts: list[SessionFacts]
    basis: str
    offered: dict[str, int]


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
    if impression := facts["impression"]:
        start |= {name: cut(str(value)) for name, value in impression.items() if value}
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


def _system(options: FocusSettings, has_words: bool, has_impressions: bool) -> str:
    points = "one point" if options.points == 1 else f"{options.points} points"
    goal = FOCUS_GOAL.format(goal=options.goal) if options.goal else ""
    words = FOCUS_WORDS.format(points=points) if has_words else ""
    impressions = FOCUS_IMPRESSIONS.format(points=points) if has_impressions else ""
    return FOCUS_SYSTEM.format(
        points=points, language=options.language, words=words, impressions=impressions, goal=goal
    )


def focus_request(conn: sqlite3.Connection, options: FocusSettings, since: str) -> FocusRequest:
    """The request for the sessions since a time (UTC, as in the database) and the impressions that wait.

    `facts` is empty if there are none.
    """
    others: Sequence[Kind] = [kind for kind in options.kinds if kind != Kind.DICTIONARY]
    lookups: Sequence[Kind] = [kind for kind in options.kinds if kind == Kind.DICTIONARY]
    sessions = list(islice(recent_facts(conn, since, others), options.max_sessions))
    words = list(islice(recent_facts(conn, since, lookups), MAX_LOOKUPS))
    revisions = dict(waiting_impressions(conn)[:MAX_IMPRESSIONS])
    impressions = list(impression_facts(conn, revisions))
    texts = _fitting(sessions, SESSIONS) + _fitting(words, LOOKUPS)
    offered = _fitting(impressions, IMPRESSIONS)
    impressions = impressions[: len(offered)]
    return FocusRequest(
        messages=[
            system(_system(options, bool(words), bool(offered))),
            user("[" + ",\n".join(texts + offered) + "]"),
        ],
        facts=sessions + words + impressions,
        basis=json.dumps([_system(options, bool(words), False), texts]),
        offered={str(session["session"]): revisions[session["session"]] for session in impressions},
    )
