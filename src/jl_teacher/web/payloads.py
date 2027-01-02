"""JSON for the UI: sessions with their content, messages and the events of a chat answer."""

from typing import Literal, NotRequired, TypedDict, assert_never, cast

from flask import Response, jsonify

from jl_teacher.repository import conversations, corrections, impressions, lookups, renders, summaries
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.conversations import Situation
from jl_teacher.repository.corrections import CorrectionResult
from jl_teacher.repository.impressions import Impression
from jl_teacher.repository.lookups import StoredLookup
from jl_teacher.repository.messages import Message, MessageHelp
from jl_teacher.repository.renders import KanjiResult, NoKanjiResult, ReadPhoto, UnreadPhoto
from jl_teacher.repository.sessions import Kind, Session
from jl_teacher.repository.summaries import SummaryResult
from jl_teacher.services.impressions import FocusState, focus_state
from jl_teacher.services.lookup import visible_entries
from jl_teacher.services.titles import PLACEHOLDER_NAMES
from jl_teacher.web.cancellation import CANCELLED, keep_result
from jl_teacher.web.common import assistant, db, settings
from jl_teacher.web.responses import json_error, require_session, translated


class KanjiPayload(KanjiResult):
    """The recognition result with the address of the image."""

    image_url: str


class NoKanjiPayload(NoKanjiResult):
    """See KanjiPayload."""

    image_url: str


class UnreadPhotoPayload(UnreadPhoto):
    """See KanjiPayload."""

    image_url: str


class ReadPhotoPayload(ReadPhoto):
    """See KanjiPayload."""

    image_url: str


RenderPayload = KanjiPayload | NoKanjiPayload | UnreadPhotoPayload | ReadPhotoPayload


class MessagePayload(TypedDict):
    """A message with the addresses of its attachments."""

    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: str
    images: list[str]
    help: MessageHelp | None
    is_misheard: bool


class LevelPayload(TypedDict):
    """How the page presents the content at the level of the learner, see LevelProfile."""

    is_help_open: bool
    listed_corrections: int
    has_whole_replies: bool  # the suggested answers of a conversation are sentences that can be sent
    visible_definitions: int | None  # None: all
    reading: Literal["hiragana", "katakana"]
    is_reading_open: bool


class SummaryPayload(SummaryResult):
    """A summary with the corrections that do not count, because the learner said something else."""

    misheard: list[int]  # positions in the corrections


class SessionPayload(TypedDict):
    """Everything the UI shows for one session. The content of its kind is None until it exists."""

    session: Session
    level: LevelPayload
    messages: list[MessagePayload]
    render: NotRequired[RenderPayload | None]
    correction: NotRequired[CorrectionResult | None]
    situation: NotRequired[Situation | None]
    partner_line: NotRequired[str | None]  # the last one that the learner can answer
    summary: NotRequired[SummaryPayload | None]  # None: the conversation is open
    lookup: NotRequired[StoredLookup | None]
    impression: NotRequired[Impression | None]
    focus: NotRequired[FocusState | None]


class UserEvent(TypedDict):
    """The stored question and its session."""

    type: Literal["user"]
    message: MessagePayload
    session: Session


class DeltaEvent(TypedDict):
    """A piece of the answer."""

    type: Literal["delta"]
    text: str


class DoneEvent(TypedDict):
    """The stored answer and the (possibly renamed) session."""

    type: Literal["done"]
    message: MessagePayload
    session: Session


class ErrorEvent(TypedDict):
    """The answer failed, was cancelled or is not needed (the question stays), or the session was deleted."""

    type: Literal["error"]
    message: str
    page: NotRequired[str]  # see solution() in web/responses.py


ChatEvent = UserEvent | DeltaEvent | DoneEvent | ErrorEvent


def image_url(session_id: int, image_id: int) -> str:
    """The address of an image.

    Args:
        session_id: The id of the session.
        image_id: The id of the image.

    Returns:
        The path without the host.
    """
    return f"/api/sessions/{session_id}/images/{image_id}"


def render_payload(session_id: int) -> RenderPayload | None:
    """The image of a session with what was recognized.

    Args:
        session_id: The id of the session.

    Returns:
        The result with the address of the image, None if there is none.
    """
    render = renders.get_render(db(), session_id)
    if render is None:
        return None
    payload = {**render["result"], "image_url": image_url(session_id, render["image_id"])}
    return cast(RenderPayload, payload)  # mypy cannot add a key to a union


def message_payload(session_id: int, message: Message) -> MessagePayload:
    """A message with attachment URLs instead of ids.

    Args:
        session_id: The id of the session.
        message: The stored message.

    Returns:
        The message for the page.
    """
    return {
        "id": message["id"],
        "role": message["role"],
        "content": message["content"],
        "created_at": message["created_at"],
        "images": [image_url(session_id, image_id) for image_id in message["image_ids"]],
        "help": message["help"],
        "is_misheard": message["is_misheard"],
    }


def named(session: Session) -> Session:
    """The session as the UI shows it.

    Args:
        session: The stored session.

    Returns:
        The session, with a placeholder in the language of the interface if it has no name.
    """
    if session["name_source"] != "default":
        return session
    return {**session, "name": translated(PLACEHOLDER_NAMES[Kind(session["kind"])])}


def _level_payload() -> LevelPayload:
    profile = settings().profile
    return {
        "is_help_open": profile.is_help_open,
        "listed_corrections": profile.listed_corrections,
        "has_whole_replies": profile.replies == "sentences",
        "visible_definitions": profile.visible_definitions,
        "reading": profile.reading,
        "is_reading_open": profile.is_reading_open,
    }


def _lookup_payload(session_id: int) -> StoredLookup | None:
    lookup = lookups.get_lookup(db(), session_id)
    if lookup:
        lookup["result"]["entries"] = visible_entries(lookup, assistant().languages)
    return lookup


def _summary_payload(session_id: int) -> SummaryPayload | None:
    summary = summaries.get_summary(db(), session_id)
    if summary is None:
        return None
    history = message_repo.list_messages(db(), session_id)
    misheard = [
        i for i, item in enumerate(summary["corrections"]) if message_repo.is_only_misheard(item["quote"], history)
    ]
    return {**summary, "misheard": misheard}


def session_payload(session_id: int) -> SessionPayload:
    """The session with its messages and the content of its kind.

    Args:
        session_id: The id of the session.

    Returns:
        The payload. Responds with status 404 if the session does not exist.
    """
    session = require_session(session_id)
    messages = message_repo.list_messages(db(), session_id)
    payload: SessionPayload = {
        "session": named(session),
        "level": _level_payload(),
        "messages": [message_payload(session_id, m) for m in messages],
    }
    match kind := Kind(session["kind"]):
        case Kind.KANJI:
            payload["render"] = render_payload(session_id)
        case Kind.CORRECTION:
            correction = corrections.get_correction(db(), session_id)
            payload["correction"] = correction and correction["result"]
        case Kind.CONVERSATION:
            payload["situation"] = conversations.get_situation(db(), session_id)
            lines = message_repo.understood_lines(messages)
            payload["partner_line"] = lines[-1]["content"] if lines else None
            payload["summary"] = _summary_payload(session_id)
        case Kind.DICTIONARY:
            payload["lookup"] = _lookup_payload(session_id)
        case Kind.IMPRESSION:
            impression = impressions.get_impression(db(), session_id)
            payload["impression"] = impression
            payload["focus"] = focus_state(db(), session_id, impression) if impression else None
            payload["render"] = render_payload(session_id)
        case Kind.POINT:
            pass  # is only shown in its report
        case _:
            assert_never(kind)
    return payload


def commit_result(session_id: int) -> Response | tuple[Response, int]:
    """Commit the changes of the request, unless it was cancelled.

    Args:
        session_id: The id of the session.

    Returns:
        The session as SessionPayload. If the request was cancelled, status 409 and nothing is stored.
    """
    if not keep_result():
        return json_error(409, CANCELLED)
    db().commit()
    return jsonify(session_payload(session_id))
