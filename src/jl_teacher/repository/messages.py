"""Chat messages and their image attachments."""

import json
import sqlite3
from collections.abc import Iterable, Iterator
from typing import Literal, NamedTuple, TypedDict

from jl_teacher.kana import spoken_form
from jl_teacher.repository.sessions import touch_session

COLUMNS = "id, role, content, created_at, help, is_misheard"

# Answer of the conversation partner to a message without a usable meaning
NOT_UNDERSTOOD = "すみません、よく分かりません。日本語でお願いします。"

# What the learner asked for: words for a description, an idea, or a way to ask about the partner's last line
type HelpKind = Literal["describe", "ideas", "not_understood"]


class AskedHelp(TypedDict):
    """What the learner asked the Answer Assistant before a message."""

    kind: HelpKind
    wish: str  # description of what to say, in any language, empty for the other kinds
    suggestions: list[str]  # at least one sentence
    chosen: int | None  # index of the sentence that the learner took over and could change


class MessageHelp(TypedDict, total=False):
    """What helps the learner with a message of a conversation. Only what the level needs."""

    translation: str
    paraphrase: str  # the same in easier Japanese
    replies: list[str]  # what the learner could answer: sentences or keywords
    how_to_say: str  # the last words of the learner in Japanese, if they were in another language
    asked: AskedHelp  # only for messages of the learner


class Message(TypedDict):
    """A chat message with the ids of its attachments in their order."""

    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: str
    help: MessageHelp | None
    image_ids: list[int]
    is_misheard: bool  # the learner said something else, only possible for a message of the learner


def understood_lines(history: Iterable[Message]) -> list[Message]:
    """The conversation without what the partner did not understand.

    Args:
        history: The messages, oldest first.

    Returns:
        The messages without each NOT_UNDERSTOOD and the message of the learner before it.
    """
    lines: list[Message] = []
    for message in history:
        if message["role"] == "assistant" and message["content"] == NOT_UNDERSTOOD:
            if lines and lines[-1]["role"] == "user":
                lines.pop()
        else:
            lines.append(message)
    return lines


def is_only_misheard(phrase: str, history: Iterable[Message]) -> bool:
    """Whether the learner said a phrase only in messages that were misheard.

    Args:
        phrase: A part of a message.
        history: The messages.

    Returns:
        False also if no message contains the phrase.
    """
    spoken = spoken_form(phrase)
    said = [
        message["is_misheard"]
        for message in history
        if message["role"] == "user" and spoken in spoken_form(message["content"])
    ]
    return bool(said) and all(said)


class LearnerTurn(NamedTuple):
    """A message of the learner in a conversation.

    Attributes:
        message: The message.
        partner: The last line of the partner before it, NOT_UNDERSTOOD left out.
        offered: Answers that the app showed: replies to this line, and the last message in Japanese.
    """

    message: Message
    partner: Message | None
    offered: list[str]


def learner_turns(history: Iterable[Message]) -> Iterator[LearnerTurn]:
    """What the learner said and what it answers.

    Args:
        history: The messages, oldest first.

    Yields:
        Every message of the learner.
    """
    partner, how_to_say = None, ""
    for message in history:
        content: MessageHelp = message["help"] or {}
        if message["role"] == "user":
            replies: list[str] = (partner["help"] or {}).get("replies", []) if partner else []
            yield LearnerTurn(message, partner, [*replies, how_to_say])
        elif message["content"] == NOT_UNDERSTOOD:
            how_to_say = content.get("how_to_say", "")
        else:
            partner, how_to_say = message, ""


def used_suggestions(turn: LearnerTurn) -> list[str]:
    """The suggestions that the learner used in a message.

    Args:
        turn: The message with what was offered.

    Returns:
        In the form of `spoken_form`: sentences of the Answer Assistant that the message contains, the one that the
        learner chose and changed, and an offered answer if it is the whole message. Parts of an offered answer do not
        count, because it can be a keyword for a sentence that the learner builds.
    """
    text = spoken_form(turn.message["content"])
    used = [text] if text and text in map(spoken_form, turn.offered) else []
    if asked := (turn.message["help"] or {}).get("asked"):
        chosen = "" if asked["chosen"] is None else spoken_form(asked["suggestions"][asked["chosen"]])
        sentences = filter(None, map(spoken_form, asked["suggestions"]))
        used += [sentence for sentence in sentences if sentence == chosen or sentence in text]
    return used


def is_suggested(turn: LearnerTurn) -> bool:
    """Whether the learner said a suggested sentence without a change.

    Args:
        turn: The message with what was offered.

    Returns:
        True if nobody hears a difference to one of the suggestions.
    """
    return spoken_form(turn.message["content"]) in used_suggestions(turn)


def add_message(
    conn: sqlite3.Connection, session_id: int, role: str, content: str, image_ids: list[int] | None = None
) -> int:
    """Store a chat message.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        role: `user` or `assistant`.
        content: The text.
        image_ids: Attached images of the same session.

    Returns:
        The id of the message.

    Raises:
        RuntimeError: If the database returns no id.
    """
    cursor = conn.execute(
        "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)", (session_id, role, content)
    )
    message_id = cursor.lastrowid
    if message_id is None:
        raise RuntimeError("INSERT into messages returned no id")
    conn.executemany(
        "INSERT INTO message_images (message_id, image_id, position) VALUES (?, ?, ?)",
        [(message_id, image_id, position) for position, image_id in enumerate(image_ids or [])],
    )
    return message_id


def set_help(conn: sqlite3.Connection, message_id: int, content: MessageHelp) -> None:
    """Store what helps the learner with a message.

    Args:
        conn: The caller commits.
        message_id: The id of the message.
        content: The help, which replaces an earlier one.
    """
    conn.execute("UPDATE messages SET help = ? WHERE id = ?", (json.dumps(content, ensure_ascii=False), message_id))


def set_misheard(conn: sqlite3.Connection, session_id: int, message_id: int, is_misheard: bool) -> bool:
    """Store whether the speech recognition misunderstood the learner.

    Args:
        conn: The caller commits.
        session_id: The id of the session.
        message_id: The id of the message.
        is_misheard: False takes it back.

    Returns:
        False if the session has no such message of the learner.
    """
    cursor = conn.execute(
        "UPDATE messages SET is_misheard = ? WHERE id = ? AND session_id = ? AND role = 'user'",
        (is_misheard, message_id, session_id),
    )
    if cursor.rowcount:
        touch_session(conn, session_id)
    return cursor.rowcount > 0


def _with_attachments(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[Message]:
    """The messages of the rows with COLUMNS."""
    if not rows:
        return []
    links = conn.execute(
        "SELECT message_id, image_id FROM message_images WHERE message_id IN (SELECT value FROM json_each(?)) "
        "ORDER BY message_id, position",
        (json.dumps([row["id"] for row in rows]),),
    )
    attachments: dict[int, list[int]] = {}
    for link in links:
        attachments.setdefault(link["message_id"], []).append(link["image_id"])
    return [
        {
            "id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "created_at": row["created_at"],
            "help": json.loads(row["help"]) if row["help"] else None,
            "image_ids": attachments.get(row["id"], []),
            "is_misheard": bool(row["is_misheard"]),
        }
        for row in rows
    ]


def get_message(conn: sqlite3.Connection, session_id: int, message_id: int) -> Message | None:
    """One message of a session.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        message_id: The id of the message.

    Returns:
        The message, None if the session does not contain it.
    """
    row = conn.execute(
        f"SELECT {COLUMNS} FROM messages WHERE id = ? AND session_id = ?",  # noqa: S608  # nosec B608
        (message_id, session_id),
    ).fetchone()
    return _with_attachments(conn, [row])[0] if row else None


def recent_messages(conn: sqlite3.Connection, session_id: int, limit: int) -> list[Message]:
    """The last messages as context for the model.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        limit: The maximum number.

    Returns:
        The messages, oldest first, starting with one of the user.
    """
    history = list_messages(conn, session_id, limit=limit)
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


def list_messages(conn: sqlite3.Connection, session_id: int, limit: int | None = None) -> list[Message]:
    """The messages of a session.

    Args:
        conn: The database connection.
        session_id: The id of the session.
        limit: Only the newest ones. None: all.

    Returns:
        The messages, oldest first.
    """
    query = f"SELECT {COLUMNS} FROM messages WHERE session_id = ? ORDER BY id DESC"  # noqa: S608  # nosec B608
    params: tuple[int, ...] = (session_id,)
    if limit is not None:
        query += " LIMIT ?"
        params = (session_id, limit)
    return _with_attachments(conn, conn.execute(query, params).fetchall()[::-1])
