"""Content with at most one row per session, except the render, which needs its image."""

import json
import sqlite3
from collections.abc import Mapping
from typing import Any, get_origin

from pydantic import BaseModel

from jl_teacher.repository.document_format import (
    CorrectionPart,
    ImpressionPart,
    LookupPart,
    PointPart,
    SessionDocument,
    SituationPart,
    SummaryPart,
)

# Field of the document: table and model, whose fields are the columns. Only these constants become part of the SQL.
TABLES: Mapping[str, tuple[str, type[BaseModel]]] = {
    "correction": ("corrections", CorrectionPart),
    "lookup": ("lookups", LookupPart),
    "situation": ("conversations", SituationPart),
    "summary": ("conversation_summaries", SummaryPart),
    "impression": ("impressions", ImpressionPart),
    "point": ("points", PointPart),
}


def _json_columns(model: type[BaseModel]) -> set[str]:
    """The columns with JSON: the fields of the type `dict[...]`."""
    return {name for name, field in model.model_fields.items() if get_origin(field.annotation) is dict}


def read_content(conn: sqlite3.Connection, session_id: int) -> dict[str, dict[str, Any] | None]:
    """The content of a session from TABLES.

    Args:
        conn: The database.
        session_id: The local id of the session.

    Returns:
        The values per field of the document, not checked. None if the session has no such content.

    Raises:
        ValueError: If a row contains invalid JSON.
    """
    content: dict[str, dict[str, Any] | None] = {}
    for name, (table, model) in TABLES.items():
        columns = ", ".join(model.model_fields)
        query = f"SELECT {columns} FROM {table} WHERE session_id = ?"  # noqa: S608  # nosec B608
        row = conn.execute(query, (session_id,)).fetchone()
        content[name] = {**row, **{key: json.loads(row[key]) for key in _json_columns(model)}} if row else None
    return content


def write_content(conn: sqlite3.Connection, session_id: int, document: SessionDocument) -> None:
    """Replace the content of a session in TABLES.

    Args:
        conn: The caller commits.
        session_id: The local id of the session.
        document: The new content.
    """
    for name, (table, model) in TABLES.items():
        conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))  # noqa: S608  # nosec B608
        part: BaseModel | None = getattr(document, name)
        if part is None:
            continue
        values = part.model_dump()
        values |= {key: json.dumps(values[key], ensure_ascii=False) for key in _json_columns(model)}
        columns, places = ", ".join(values), ", ?" * len(values)
        query = f"INSERT INTO {table} (session_id, {columns}) VALUES (?{places})"  # noqa: S608  # nosec B608
        conn.execute(query, (session_id, *values.values()))
