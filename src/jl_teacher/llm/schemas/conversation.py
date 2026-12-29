"""Schema of a turn of the conversation partner."""

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class ConversationTurn(StrictSchema):
    """The partner's answer together with the inferred situation.

    `learner_role` is only there because the model otherwise confuses the learner's role with its own.
    """

    purpose = (
        "The partner's answer together with the inferred situation.\n"
        "\n"
        "`learner_role` is only there because the model otherwise confuses the learner's role with its own."
    )

    understood: bool = Field(description="False only if the learner's last message is not Japanese or makes no sense.")
    scenario: str = Field(description="Place and occasion as a short Japanese phrase, e.g. ラーメン屋で食事する.")
    learner_role: str = Field(description="Whom the learner plays, in Japanese, e.g. 客.")
    partner_role: str = Field(description="Whom you play, in Japanese: the person the learner talks to, e.g. 店員.")
    reply: str = Field(description="What you say as partner_role to learner_role, only in Japanese.")


class ParaphrasedTurn(ConversationTurn):
    """See ConversationTurn, for levels at which the learner gets the reply in easier words."""

    paraphrase: str = Field(description="The reply in easier Japanese words.")


class AssistedTurn(ConversationTurn):
    """See ConversationTurn, for levels at which the learner gets help with the next answer."""

    replies: list[str] = Field(description="What the learner could say next, in Japanese.")
    how_to_say: str = Field(description="The learner's message in Japanese if it is in another language, else empty.")


class TranslatedTurn(AssistedTurn):
    """See AssistedTurn, with a translation."""

    translation: str = Field(description="Translation of the reply.")
