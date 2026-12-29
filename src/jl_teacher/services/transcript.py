"""The lines of a conversation as material for the model."""

from collections.abc import Iterable, Sequence

from jl_teacher.repository.messages import Message
from jl_teacher.services.conversation import NOT_UNDERSTOOD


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


def as_material(lines: Sequence[Message]) -> list[dict[str, str]]:
    """The lines with their speaker, for a JSON message to the model.

    Args:
        lines: The messages, oldest first.

    Returns:
        `speaker` ("learner" or "partner") and `text` of every line.
    """
    return [{"speaker": "learner" if line["role"] == "user" else "partner", "text": line["content"]} for line in lines]
