"""Schema for the photo of an impression."""

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class PhotoReading(StrictSchema):
    """What a photo shows. Everything is in Japanese."""

    purpose = "What a photo shows. Everything is in Japanese."

    lines: list[str] = Field(description="All Japanese text in reading order, exactly as written. Empty if none.")
    title: str = Field(description="Short Japanese title of at most 15 characters.")
    content: str = Field(description="One simple Japanese sentence about what the photo shows.")
