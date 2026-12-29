"""Schema of the text correction."""

from typing import Literal

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class Edit(StrictSchema):
    """One change to the learner's text."""

    purpose = "One change to the learner's text."

    original: str = Field(
        description="Exact word or phrase of the learner's text that contains the mistake, never empty."
    )
    corrected: str = Field(description="Replacement for original. Empty only if original is superfluous.")
    kind: Literal["error", "suggestion"]
    explanation: str = Field(description="What is wrong and why corrected is right.")


class Correction(StrictSchema):
    """Corrected text with the list of changes. `corrected_text` is used to locate and check the edits."""

    purpose = "Corrected text with the list of changes. `corrected_text` is used to locate and check the edits."

    is_japanese: bool
    intended_meaning: str = Field(description="What the learner wanted to say, in correct Japanese.")
    corrected_text: str = Field(description="The whole text with all edits applied.")
    edits: list[Edit]
    summary: str


class TranslatedCorrection(Correction):
    """See Correction, for levels at which the learner gets a translation."""

    translation: str = Field(description="Translation of corrected_text.")
