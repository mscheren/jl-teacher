"""Questions about the content of a session: model context per function and the streamed answer."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from typing import Any, assert_never

from jl_teacher.config import Settings
from jl_teacher.images import ImageData
from jl_teacher.kana import is_japanese_text, is_only_japanese
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.prompts.correction import QUESTION_SYSTEM
from jl_teacher.llm.prompts.kanji import CHAT_NO_RENDER, CHAT_SYSTEM
from jl_teacher.llm.prompts.lookup import LOOKUP_QUESTION_SYSTEM
from jl_teacher.llm.providers import PROVIDERS
from jl_teacher.repository import corrections, lookups, renders
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.messages import Message
from jl_teacher.repository.sessions import Kind

RENDER_IMAGE_LABEL = "[Analysed image]"
OMITTED_IMAGE_LABEL = "[An image that is no longer attached]"
NOT_JAPANESE = "The model did not answer in Japanese. Please try again."
LANGUAGE_CHECK_CHARS = 20  # an answer is shown as soon as its start of this length is Japanese


def _image_part(image: ImageData) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": image.data_url()}}


def _images_to_send(
    conn: sqlite3.Connection, session_id: int, analysed_id: int | None, history: list[Message], max_bytes: int
) -> dict[int, ImageData]:
    """The images for a request by id: the analysed one, those of the latest message and older ones up to the limit.

    Older images are added from the newest message to the oldest until one exceeds `max_bytes`.
    """
    latest = [image_id for message in history[-1:] for image_id in message["image_ids"]]
    older = [image_id for message in reversed(history[:-1]) for image_id in message["image_ids"]]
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


def _user_content(message: Message, images: dict[int, ImageData]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    if message["content"]:
        parts.append({"type": "text", "text": message["content"]})
    for image_id in message["image_ids"]:
        image = images.get(image_id)
        parts.append(_image_part(image) if image else {"type": "text", "text": OMITTED_IMAGE_LABEL})
    return parts


def kanji_messages(conn: sqlite3.Connection, settings: Settings, session_id: int) -> list[dict[str, Any]]:
    """Model context for a Kanji session: system prompt with the recognition result, then the recent history.

    The render image is attached to the first user message of the history window, so the model always sees it.
    """
    render = renders.get_render(conn, session_id)
    recognition = json.dumps(render["result"], ensure_ascii=False) if render else CHAT_NO_RENDER
    result: list[dict[str, Any]] = [{"role": "system", "content": CHAT_SYSTEM.format(recognition=recognition)}]
    history = message_repo.recent_messages(conn, session_id, settings.chat_history_limit)
    max_bytes = PROVIDERS[settings.llm_provider].max_image_bytes
    images = _images_to_send(conn, session_id, render["image_id"] if render else None, history, max_bytes)
    for index, message in enumerate(history):
        if message["role"] == "assistant":
            result.append({"role": "assistant", "content": message["content"]})
            continue
        content = _user_content(message, images)
        if index == 0 and render and render["image_id"] in images:
            analysed = _image_part(images[render["image_id"]])
            content = [{"type": "text", "text": RENDER_IMAGE_LABEL}, analysed, *content]
        result.append({"role": "user", "content": content})
    return result


def _with_history(conn: sqlite3.Connection, settings: Settings, session_id: int, system: str) -> list[dict[str, Any]]:
    """The system prompt and the recent messages of a session without images."""
    history = message_repo.recent_messages(conn, session_id, settings.chat_history_limit)
    return [{"role": "system", "content": system}, *({"role": m["role"], "content": m["content"]} for m in history)]


def correction_messages(conn: sqlite3.Connection, settings: Settings, session_id: int) -> list[dict[str, Any]]:
    """Model context for a correction session: system prompt with text and edits, then the recent history."""
    correction = corrections.get_correction(conn, session_id)
    if correction is None:
        raise ValueError(f"Session {session_id} has no correction")
    result = correction["result"]
    context = {
        "text": correction["text"],
        "intended_meaning": result["intended_meaning"],
        "edits": [
            {
                "original": segment["before"] + segment["removed"] + segment["after"],
                "corrected": segment["before"] + segment["added"] + segment["after"],
                "kind": segment["kind"],
                "explanation": segment["explanation"],
            }
            for segment in result["segments"]
            if segment["kind"] != "correct"
        ],
        "summary": result["summary"],
    }
    system = QUESTION_SYSTEM.format(correction=json.dumps(context, ensure_ascii=False))
    return _with_history(conn, settings, session_id, system)


def lookup_messages(conn: sqlite3.Connection, settings: Settings, session_id: int) -> list[dict[str, Any]]:
    """Model context for a dictionary session: system prompt with the entries, then the recent history."""
    lookup = lookups.get_lookup(conn, session_id)
    if lookup is None:
        raise ValueError(f"Session {session_id} has no word")
    context = {
        "description": lookup["query"],
        "entries": [
            {key: value for key, value in entry.items() if key not in ("source", "page", "check")}
            for entry in lookup["result"]["entries"]
        ],
    }
    system = LOOKUP_QUESTION_SYSTEM.format(lookup=json.dumps(context, ensure_ascii=False))
    return _with_history(conn, settings, session_id, system)


def japanese_only(answer: Callable[[], Iterator[str]]) -> Iterator[str]:
    """Pass on a streamed answer once its start is Japanese. An answer in another language is requested once more.

    Raises:
        LLMError: If the second answer is not Japanese either.
    """
    for _ in range(2):
        held: str | None = ""  # None once the answer is passed on
        for piece in answer():
            if held is None:
                yield piece
                continue
            held += piece
            if len(held) >= LANGUAGE_CHECK_CHARS and is_japanese_text(held):
                yield held
                held = None
        if held is None:
            return
        if is_japanese_text(held) or not held.strip():
            yield held
            return
    raise LLMError(NOT_JAPANESE)


def without_other_languages(answer: Callable[[], Iterator[str]]) -> Iterator[str]:
    """Pass on an answer after its last piece if it is completely Japanese. Otherwise it is requested once more.

    Raises:
        LLMError: If the second answer contains words of another language as well.
    """
    for _ in range(2):
        text = "".join(answer())
        if not text.strip() or is_only_japanese(text):
            yield text
            return
    raise LLMError(NOT_JAPANESE)


def stream_reply(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, session_id: int, kind: Kind
) -> Iterator[str]:
    """Stream the assistant's answer to the latest user message.

    Raises:
        LLMError: If the request to the model fails.
        ValueError: If sessions of this kind take no questions.
    """
    model, effort = settings.model_chat, settings.reasoning_effort_chat
    match kind:
        case Kind.KANJI:
            yield from llm.stream(model, kanji_messages(conn, settings, session_id), effort)
        case Kind.CORRECTION:
            messages = correction_messages(conn, settings, session_id)
            yield from japanese_only(lambda: llm.stream(model, messages, effort))
        case Kind.DICTIONARY:
            messages = lookup_messages(conn, settings, session_id)
            yield from without_other_languages(lambda: llm.stream(model, messages, effort))
        case Kind.CONVERSATION:
            raise ValueError(f"Session {session_id} is a conversation and takes no questions")
        case _:
            assert_never(kind)
