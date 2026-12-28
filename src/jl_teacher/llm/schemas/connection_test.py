"""Schema for the test of a provider."""

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class TestAnswer(StrictSchema):
    """A short answer."""

    purpose = "A short answer."

    __test__ = False  # not a test class for pytest

    answer: str = Field(description="The answer, one word.")
