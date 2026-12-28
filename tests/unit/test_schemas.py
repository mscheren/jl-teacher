"""Schemas that the APIs would reject cannot be defined."""

import pytest
from pydantic import BaseModel, Field, create_model

from jl_teacher.llm.schemas.base import StrictSchema


class _Loose(BaseModel):
    text: str


@pytest.mark.parametrize(
    "field",
    [
        (str, "default"),
        (int, Field(ge=1)),
        (dict[str, str], ...),
        (_Loose, ...),
        (list[_Loose], ...),
        (str | None, ...),
    ],
)
def test_schema_that_is_not_strict_is_rejected(field):
    with pytest.raises(TypeError, match="strict"):
        create_model("Example", __base__=StrictSchema, value=field)


def test_strict_schemas_can_contain_others():
    inner = create_model("Inner", __base__=StrictSchema, text=(str, Field(description="A text.")))
    outer = create_model("Outer", __base__=StrictSchema, items=(list[inner], ...))
    assert outer.model_json_schema()["$defs"]["Inner"]["additionalProperties"] is False


def test_docstring_is_not_sent():
    class Inner(StrictSchema):
        """For developers."""

    class Outer(StrictSchema):
        """For developers."""

        purpose = "For the model."
        items: list[Inner]

    schema = Outer.model_json_schema()
    assert schema["description"] == "For the model."
    assert "description" not in schema["$defs"]["Inner"]
