"""The lines of a conversation as material for the model."""

from collections.abc import Sequence

from jl_teacher.repository.messages import Message


def as_material(lines: Sequence[Message]) -> list[dict[str, str]]:
    """The lines with their speaker, for a JSON message to the model.

    Args:
        lines: The messages, oldest first.

    Returns:
        `speaker` ("learner" or "partner") and `text` of every line.
    """
    return [{"speaker": "learner" if line["role"] == "user" else "partner", "text": line["content"]} for line in lines]
