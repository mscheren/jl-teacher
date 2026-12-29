"""Schema of the learning summary of a conversation."""

from collections.abc import Sequence
from typing import Literal

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class PhraseCorrection(StrictSchema):
    """A phrase of the learner that is wrong or unnatural."""

    purpose = "A phrase of the learner that is wrong or unnatural."

    category: Literal["word", "grammar", "unnatural"]
    quote: str = Field(description="The phrase, copied exactly from one message of the learner.")
    better: str = Field(description="What the learner should have said instead, in Japanese.")
    explanation: str = Field(description="Why, in one or two short sentences.")
    sounds_same: bool = Field(description="True if quote and better are pronounced the same.")


class UsefulExpression(StrictSchema):
    """A phrase that the learner could have said."""

    purpose = "A phrase that the learner could have said in this conversation."

    phrase: str = Field(description="What the learner could say as learner_role, in Japanese.")
    usage: str = Field(description="When to say it, in one short sentence.")
    said_by: Literal["learner_role", "partner_role", "both"] = Field(
        description="Who says this phrase in this situation."
    )


class TranslatedExpression(UsefulExpression):
    """See UsefulExpression, for levels at which the learner gets a translation."""

    translation: str = Field(description="Translation of phrase.")


class ConversationSummary(StrictSchema):
    """What the learner can take away from a conversation. The number of entries is only stated in the prompt."""

    purpose = "What the learner can take away from the conversation."

    overview: str = Field(description="What the learner did in the conversation and what went well.")
    corrections: list[PhraseCorrection] = Field(description="Empty if the learner made no mistakes.")
    expressions: Sequence[UsefulExpression]


class TranslatedSummary(ConversationSummary):
    """See ConversationSummary, for levels at which the learner gets translations."""

    expressions: Sequence[TranslatedExpression]
