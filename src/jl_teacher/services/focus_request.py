"""The request for the learning focus: which sessions it contains and how much of each."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from itertools import islice
from typing import Any, NamedTuple

from jl_teacher.catalogue import Catalogue, catalogue
from jl_teacher.kana import is_only_japanese
from jl_teacher.llm.assistant import Assistant, Task
from jl_teacher.llm.language import JAPANESE, LanguagePolicy
from jl_teacher.llm.messages import Messages, user
from jl_teacher.llm.schemas.focus import LearningFocus
from jl_teacher.repository.learning import SessionFacts, impression_facts, recent_facts
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.impressions import waiting_impressions
from jl_teacher.services.titles import PLACEHOLDER_NAMES

REPORT = Task(prompt="focus/report", function="focus", schema=LearningFocus, retry="focus/retry")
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
    """The request for the model and the sessions that it is about.

    Attributes:
        messages: The messages after the prompt.
        values: The values for the prompt.
        facts: What the learner did. Sessions without a name have a placeholder in the language of the interface.
        basis: The part of the request that shows whether there is something new. Impressions are not part of it,
            because they leave the request after they were used.
        offered: The impressions in the messages, see `NewReport`.
    """

    messages: Messages
    values: dict[str, Any]
    facts: list[SessionFacts]
    basis: str
    offered: dict[str, int]


def cut(text: str, length: int = MAX_TEXT_LENGTH) -> str:
    """Shorten a text to one line.

    Args:
        text: The text.
        length: The maximum number of characters.

    Returns:
        The text, with an ellipsis if it was too long.
    """
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def _session_json(facts: SessionFacts, max_length: int) -> str:
    """A session for the request, without its oldest texts and last mistakes if it is too long."""
    lists: dict[str, list[Any]] = {
        "mistakes": [{name: cut(str(value)) for name, value in mistake.items()} for mistake in facts["mistakes"]],
        "helps": [{name: cut(str(value)) for name, value in item.items() if value} for item in facts["helps"]],
        "texts": [cut(text) for text in facts["texts"]],
        "questions": [cut(text) for text in facts["questions"]],
    }
    start: dict[str, Any] = {"session": facts["session"], "function": facts["function"]}
    if facts["context"]:
        start["context"] = cut(facts["context"])
    if word := facts["word"]:
        start["word"] = {name: cut(str(value), 100) for name, value in word.items() if value}
    if impression := facts["impression"]:
        start |= {name: cut(str(value)) for name, value in impression.items() if value}
    while True:
        text = json.dumps(start | {name: items for name, items in lists.items() if items}, ensure_ascii=False)
        if len(text) <= max_length or not any(lists.values()):
            return text
        longest = max(lists, key=lambda name: len(str(lists[name])))
        lists[longest].pop(-1 if longest == "mistakes" else 0)  # a summary starts with the most useful mistake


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


def _readable(facts: SessionFacts, languages: LanguagePolicy) -> SessionFacts:
    """The facts without stored explanations in another language if explanations are Japanese."""
    word, impression = facts["word"], facts["impression"]
    if languages.explanation != JAPANESE:
        return facts
    if word and not is_only_japanese(word["explanation"]):
        word = {**word, "explanation": ""}
    if impression and not is_only_japanese(impression["content"]):
        # Without any text the model would invent something
        impression = {**impression, "content": "" if impression["text"] else facts["name"]}
    return {**facts, "word": word, "impression": impression}


def _named(facts: SessionFacts, texts: Catalogue) -> SessionFacts:
    """The facts with a placeholder if the session has no name."""
    return {**facts, "name": facts["name"] or texts.render(PLACEHOLDER_NAMES[facts["function"]])}


def focus_request(conn: sqlite3.Connection, assistant: Assistant, since: str) -> FocusRequest:
    """The request for the sessions since a time (UTC, as in the database) and the impressions that wait.

    Args:
        conn: The database connection.
        assistant: Provides the options of the learning focus and the languages.
        since: The start of the period.

    Returns:
        The request. `facts` is empty if there is nothing to analyse.
    """
    options, texts_of_app = assistant.settings.focus, catalogue(assistant.settings.language)
    languages = assistant.languages
    others: Sequence[Kind] = [kind for kind in options.kinds if kind != Kind.DICTIONARY]
    lookups: Sequence[Kind] = [kind for kind in options.kinds if kind == Kind.DICTIONARY]
    sessions = list(islice(recent_facts(conn, since, others), options.max_sessions))
    words = [_readable(facts, languages) for facts in islice(recent_facts(conn, since, lookups), MAX_LOOKUPS)]
    revisions = dict(waiting_impressions(conn)[:MAX_IMPRESSIONS])
    impressions = [_readable(facts, languages) for facts in impression_facts(conn, revisions)]
    texts = _fitting(sessions, SESSIONS) + _fitting(words, LOOKUPS)
    offered = _fitting(impressions, IMPRESSIONS)
    impressions = impressions[: len(offered)]
    values = {"points": options.points, "goal": options.goal, "has_words": bool(words)}
    return FocusRequest(
        messages=[user("[" + ",\n".join(texts + offered) + "]")],
        values={**values, "has_impressions": bool(offered)},
        facts=[_named(session, texts_of_app) for session in sessions + words + impressions],
        basis=json.dumps([assistant.render(REPORT.prompt, **values, has_impressions=False), texts]),
        offered={str(session["session"]): revisions[session["session"]] for session in impressions},
    )
