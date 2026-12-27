"""Checks for session data from outside: an imported file or a document from a cloud storage."""

import json
import re
import sqlite3
from collections.abc import Callable
from typing import Any

from pydantic import TypeAdapter, ValidationError

from jl_teacher.images import detect_mime
from jl_teacher.repository.corrections import CorrectionResult
from jl_teacher.repository.lookups import LookupResult
from jl_teacher.repository.renders import PhotoResult, RenderResult

UID = re.compile(r"[a-z0-9-]{1,64}")  # becomes a part of file names
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")  # CURRENT_TIMESTAMP of SQLite

_RENDER: TypeAdapter[RenderResult | PhotoResult] = TypeAdapter(RenderResult | PhotoResult)
_CORRECTION: TypeAdapter[CorrectionResult] = TypeAdapter(CorrectionResult)
_LOOKUP: TypeAdapter[LookupResult] = TypeAdapter(LookupResult)


def _matches(pattern: re.Pattern[str]) -> Callable[[Any], bool]:
    return lambda value: isinstance(value, str) and pattern.fullmatch(value) is not None


def _is_json_of(adapter: TypeAdapter[Any]) -> Callable[[Any], bool]:
    def check(value: Any) -> bool:
        try:
            adapter.validate_json(value, strict=True)
        except ValidationError:
            return False
        return True

    return check


def check_render(value: dict[str, Any]) -> dict[str, Any]:
    """The unchanged result of an image recognition. Raises a ValueError if the app could not show it."""
    _RENDER.validate_python(value, strict=True)
    return value


def check_correction(value: dict[str, Any]) -> dict[str, Any]:
    """The unchanged result of a correction. Raises a ValueError if the app could not show it."""
    _CORRECTION.validate_python(value, strict=True)
    return value


def check_lookup(value: dict[str, Any]) -> dict[str, Any]:
    """The unchanged result of a search for a word. Raises a ValueError if the app could not show it."""
    _LOOKUP.validate_python(value, strict=True)
    return value


def _status(result: str) -> str | None:
    """The status of a render as the app reads it. SQLite uses the first one of repeated keys instead."""
    value = json.loads(result)
    return str(value.get("status")) if isinstance(value, dict) else None


def add_functions(conn: sqlite3.Connection) -> None:
    """Make the checks available in SQL."""
    functions: dict[str, Callable[[Any], Any]] = {
        "image_type": detect_mime,
        "is_text": lambda value: isinstance(value, str),  # invalid UTF-8 is an error of the query
        "render_status": _status,
        "is_uid": _matches(UID),
        "is_time": _matches(TIME),
        "is_render": _is_json_of(_RENDER),
        "is_correction": _is_json_of(_CORRECTION),
        "is_lookup": _is_json_of(_LOOKUP),
    }
    for name, function in functions.items():
        conn.create_function(name, 1, function, deterministic=True)
