"""Questions about the content of a session: model context per function and the streamed answer."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from typing import Any, assert_never

from jl_teacher.config import Settings
from jl_teacher.kana import is_japanese_text
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.prompts.correction import QUESTION_SYSTEM
from jl_teacher.llm.prompts.kanji import CHAT_NO_RENDER, CHAT_SYSTEM
from jl_teacher.repository import corrections, renders
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.messages import Message
from jl_teacher.repository.sessions import Kind

RENDER_IMAGE_LABEL = "[Analysed image]"
LANGUAGE_CHECK_CHARS = 20  # an answer is shown as soon as its start of this length is Japanese


def _image_part(conn: sqlite3.Connection, session_id: int, image_id: int) -> dict[str, Any] | None:
    image = renders.get_image(conn, session_id, image_id)
    return {"type": "image_url", "image_url": {"url": image.data_url()}} if image else None


def _user_content(conn: sqlite3.Connection, session_id: int, message: Message) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    if message["content"]:
        parts.append({"type": "text", "text": message["content"]})
    for image_id in message["image_ids"]:
        part = _image_part(conn, session_id, image_id)
        if part:
            parts.append(part)
    return parts


def kanji_messages(conn: sqlite3.Connection, settings: Settings, session_id: int) -> list[dict[str, Any]]:
    """Model context for a Kanji session: system prompt with the recognition result, then the recent history.

    The render image is attached to the first user message of the history window, so the model always sees it.
    """
    render = renders.get_render(conn, session_id)
    recognition = json.dumps(render["result"], ensure_ascii=False) if render else CHAT_NO_RENDER
    result: list[dict[str, Any]] = [{"role": "system", "content": CHAT_SYSTEM.format(recognition=recognition)}]
    history = message_repo.recent_messages(conn, session_id, settings.chat_history_limit)
    for index, message in enumerate(history):
        if message["role"] == "assistant":
            result.append({"role": "assistant", "content": message["content"]})
            continue
        content = _user_content(conn, session_id, message)
        if index == 0 and render:
            render_part = _image_part(conn, session_id, render["image_id"])
            if render_part:
                content = [{"type": "text", "text": RENDER_IMAGE_LABEL}, render_part, *content]
        result.append({"role": "user", "content": content})
    return result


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
    history = message_repo.recent_messages(conn, session_id, settings.chat_history_limit)
    return [{"role": "system", "content": system}, *({"role": m["role"], "content": m["content"]} for m in history)]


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
    raise LLMError("The model did not answer in Japanese. Please try again.")


def stream_reply(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, session_id: int, kind: Kind
) -> Iterator[str]:
    """Stream the assistant's answer to the latest user message.

    Raises:
        LLMError: If the Gemini call fails.
        ValueError: If sessions of this kind take no questions.
    """
    model, effort = settings.model_chat, settings.reasoning_effort_chat
    match kind:
        case Kind.KANJI:
            yield from llm.stream(model, kanji_messages(conn, settings, session_id), effort)
        case Kind.CORRECTION:
            messages = correction_messages(conn, settings, session_id)
            yield from japanese_only(lambda: llm.stream(model, messages, effort))
        case Kind.CONVERSATION:
            raise ValueError(f"Session {session_id} is a conversation and takes no questions")
        case _:
            assert_never(kind)
