"""All response schemas follow the strict rules, which are the same for OpenAI, Azure and the Claude API."""

import importlib
import pkgutil

import pytest

from jl_teacher.llm import schemas
from jl_teacher.llm.schemas.base import StrictSchema

for module in pkgutil.iter_modules(schemas.__path__):
    importlib.import_module(f"{schemas.__name__}.{module.name}")

KEYWORDS = {"$defs", "$ref", "additionalProperties", "description", "enum", "items", "properties", "required", "title"}


def _check(node: dict) -> None:
    assert node.keys() - {"type"} <= KEYWORDS
    if node.get("type") == "object":
        assert node["additionalProperties"] is False
        assert node["required"] == list(node["properties"])
        for value in node["properties"].values():
            _check(value)
    if node.get("type") == "array":
        _check(node["items"])
    for value in node.get("$defs", {}).values():
        _check(value)


@pytest.mark.parametrize("schema", StrictSchema.__subclasses__(), ids=lambda schema: schema.__name__)
def test_schema_is_strict(schema):
    definition = schema.model_json_schema()
    assert definition["type"] == "object"
    _check(definition)
