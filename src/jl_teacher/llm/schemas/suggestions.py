"""Schema of the suggestions for the learner's next answer in a conversation."""

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class SuggestedAnswer(StrictSchema):
    """A sentence that the learner can say next."""

    purpose = "A sentence that the learner can say next."

    sentence: str = Field(description="What learner_role says next, only in Japanese.")
    note: str = Field(description="What it means and how it sounds, in one short sentence.")


class AnswerSuggestions(StrictSchema):
    """Suggestions for the next answer. Their number is only stated in the prompt."""

    purpose = "Suggestions for what the learner can say next."

    understood: bool = Field(description="False only if the description does not show any intention.")
    suggestions: list[SuggestedAnswer] = Field(description="Empty only if understood is false.")
