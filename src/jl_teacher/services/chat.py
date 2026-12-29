"""The streamed answer to a question about the content of a session."""

import sqlite3
from collections.abc import Iterator

from jl_teacher.config import Settings
from jl_teacher.images import ImageData
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.messages import Messages, history, model_answer, user
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository import renders
from jl_teacher.repository.messages import Message
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.questions import QUESTIONS

RENDER_IMAGE_LABEL = "[Analysed image]"
OMITTED_IMAGE_LABEL = "[An image that is no longer attached]"


def _images_to_send(
    conn: sqlite3.Connection, session_id: int, analysed_id: int | None, recent: list[Message], max_bytes: int
) -> dict[int, ImageData]:
    """The images for a request by id: the analysed one, those of the latest message and older ones up to the limit.

    Older images are added from the newest message to the oldest until one exceeds `max_bytes`.
    """
    latest = [image_id for message in recent[-1:] for image_id in message["image_ids"]]
    older = [image_id for message in reversed(recent[:-1]) for image_id in message["image_ids"]]
    always = latest if analysed_id is None else [analysed_id, *latest]
    images: dict[int, ImageData] = {}
    size = 0
    for index, image_id in enumerate([*always, *older]):
        image = renders.get_image(conn, session_id, image_id)
        if image is None:
            continue
        size += len(image.data)
        if index >= len(always) and size > max_bytes:
            break
        images[image_id] = image
    return images


def _user_content(message: Message, images: dict[int, ImageData]) -> list[str | ImageData]:
    text = [message["content"]] if message["content"] else []
    return [*text, *(images.get(image_id, OMITTED_IMAGE_LABEL) for image_id in message["image_ids"])]


def _with_images(conn: sqlite3.Connection, settings: Settings, session_id: int, recent: list[Message]) -> Messages:
    """The messages with their images.

    The analysed image is attached to the first message of the history window, so the model always sees it.
    """
    render = renders.get_render(conn, session_id)
    max_bytes = PROVIDERS[settings.llm_provider].max_image_bytes
    images = _images_to_send(conn, session_id, render["image_id"] if render else None, recent, max_bytes)
    result: Messages = []
    for index, message in enumerate(recent):
        if message["role"] == "assistant":
            result.append(model_answer(message["content"]))
            continue
        content = _user_content(message, images)
        if index == 0 and render and render["image_id"] in images:
            content = [RENDER_IMAGE_LABEL, images[render["image_id"]], *content]
        result.append(user(content))
    return result


def stream_reply(conn: sqlite3.Connection, assistant: Assistant, session_id: int, kind: Kind) -> Iterator[str]:
    """Stream the assistant's answer to the latest user message.

    Args:
        conn: The database.
        assistant: Sends the request.
        session_id: The session, whose last message is the question.
        kind: The kind of the session.

    Yields:
        The answer in pieces.

    Raises:
        LLMError: If the request to the model fails or the answer is in the wrong language twice.
        ValueError: If the session takes no questions or has no content yet.
    """
    question = QUESTIONS.get(kind)
    if question is None:
        raise ValueError(f"Session {session_id} takes no questions")
    values = question.context(conn, session_id, assistant.languages)
    if values is None:
        raise ValueError(f"Session {session_id} has no content yet")
    settings = assistant.settings
    recent = message_repo.recent_messages(conn, session_id, settings.chat_history_limit)
    messages = _with_images(conn, settings, session_id, recent) if question.with_images else history(recent)
    yield from question.deliver(
        lambda: assistant.stream(question.prompt, "chat", messages, **values), assistant.languages
    )
