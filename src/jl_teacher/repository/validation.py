"""Checks for the content of documents."""

import re
from typing import Any

from pydantic import TypeAdapter

from jl_teacher.repository.corrections import CorrectionResult
from jl_teacher.repository.lookups import LookupResult
from jl_teacher.repository.messages import MessageHelp
from jl_teacher.repository.renders import PhotoResult, RenderResult
from jl_teacher.repository.summaries import SummaryResult

UID = re.compile(r"[a-z0-9-]{1,64}")  # becomes a part of file names
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")  # CURRENT_TIMESTAMP of SQLite

_RENDER: TypeAdapter[RenderResult | PhotoResult] = TypeAdapter(RenderResult | PhotoResult)
_CORRECTION: TypeAdapter[CorrectionResult] = TypeAdapter(CorrectionResult)
_LOOKUP: TypeAdapter[LookupResult] = TypeAdapter(LookupResult)
_SUMMARY: TypeAdapter[SummaryResult] = TypeAdapter(SummaryResult)
_HELP: TypeAdapter[MessageHelp] = TypeAdapter(MessageHelp)


def check_render(value: dict[str, Any]) -> dict[str, Any]:
    """Check that the app can show the result of an image recognition.

    Args:
        value: The result from a document.

    Returns:
        The unchanged result.

    Raises:
        ValueError: If the app could not show it.
    """
    _RENDER.validate_python(value, strict=True)
    return value


def check_correction(value: dict[str, Any]) -> dict[str, Any]:
    """Check that the app can show a correction.

    Args:
        value: The result from a document.

    Returns:
        The unchanged result.

    Raises:
        ValueError: If the app could not show it.
    """
    _CORRECTION.validate_python(value, strict=True)
    return value


def check_lookup(value: dict[str, Any]) -> dict[str, Any]:
    """Check that the app can show the result of a search for a word.

    Args:
        value: The result from a document.

    Returns:
        The unchanged result.

    Raises:
        ValueError: If the app could not show it.
    """
    _LOOKUP.validate_python(value, strict=True)
    return value


def check_summary(value: dict[str, Any]) -> dict[str, Any]:
    """Check that the app can show the summary of a conversation.

    Args:
        value: The summary from a document.

    Returns:
        The unchanged summary.

    Raises:
        ValueError: If the app could not show it.
    """
    _SUMMARY.validate_python(value, strict=True)
    return value


def check_help(value: dict[str, Any]) -> dict[str, Any]:
    """Check that the app can show the help for a message.

    Args:
        value: The help from a document or a request.

    Returns:
        The unchanged help.

    Raises:
        ValueError: If the app could not show it.
    """
    asked = _HELP.validate_python(value, strict=True).get("asked")
    if asked and not asked["suggestions"]:
        raise ValueError("There are no suggestions")
    if asked and asked["chosen"] is not None and not 0 <= asked["chosen"] < len(asked["suggestions"]):
        raise ValueError("The chosen suggestion does not exist")
    return value
