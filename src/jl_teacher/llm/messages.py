"""Messages for the model in the format of the Chat Completions API."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from jl_teacher.images import ImageData

Messages = list[dict[str, Any]]


def _part(content: str | ImageData) -> dict[str, Any]:
    if isinstance(content, str):
        return {"type": "text", "text": content}
    return {"type": "image_url", "image_url": {"url": content.data_url()}}


def system(text: str) -> dict[str, Any]:
    """The message with the rules for the model.

    Args:
        text: The complete prompt.

    Returns:
        The message, which has to be the first one, because some models accept it only there.
    """
    return {"role": "system", "content": text}


def user(content: str | Sequence[str | ImageData]) -> dict[str, Any]:
    """A message of the user.

    Args:
        content: A text, or texts and images in the order in which the model sees them.

    Returns:
        The message.
    """
    return {"role": "user", "content": content if isinstance(content, str) else [_part(part) for part in content]}


def model_answer(text: str) -> dict[str, Any]:
    """An earlier answer of the model.

    Args:
        text: The answer.

    Returns:
        The message.
    """
    return {"role": "assistant", "content": text}


def history(messages: Iterable[Mapping[str, Any]]) -> Messages:
    """Stored messages without their images.

    Args:
        messages: Messages with `role` and `content`, the oldest first.

    Returns:
        One message for the model per stored message.
    """
    return [{"role": message["role"], "content": message["content"]} for message in messages]
