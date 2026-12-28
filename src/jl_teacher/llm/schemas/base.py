"""Base class of all schemas."""

from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, GetJsonSchemaHandler
from pydantic_core import CoreSchema

# What strict structured output accepts at OpenAI, Azure and the Claude API
KEYWORDS = {"$defs", "$ref", "additionalProperties", "description", "enum", "items", "properties", "required", "title"}


def _check(node: dict[str, Any]) -> None:
    """Raise a TypeError if a part of a JSON schema is not strict."""
    if unknown := node.keys() - KEYWORDS - {"type"}:
        raise TypeError(f"Not allowed in a strict schema: {', '.join(sorted(unknown))}")
    properties = node.get("properties", {})
    if node.get("type") == "object":
        if node.get("additionalProperties") is not False or node.get("required", []) != list(properties):
            raise TypeError("A strict object has only required fields")
    for part in (*properties.values(), *node.get("$defs", {}).values(), *filter(None, [node.get("items")])):
        _check(part)


class StrictSchema(BaseModel):
    """Strict structured output requires `additionalProperties: false` on every object.

    Attributes:
        purpose: Description of the object for the model. The docstring is not sent.
    """

    purpose: ClassVar[str] = ""

    model_config = ConfigDict(json_schema_extra={"additionalProperties": False})

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler) -> dict[str, Any]:
        """The JSON schema with `purpose` as the description."""
        result = handler(core_schema)
        schema = handler.resolve_ref_schema(result)
        schema.pop("description", None)
        if cls.purpose:
            schema["description"] = cls.purpose
        return result

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        """Raise a TypeError if the APIs would reject the schema of the class."""
        super().__pydantic_init_subclass__(**kwargs)
        _check(cls.model_json_schema())
