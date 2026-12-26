"""Schema of the learning focus."""

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class LearningPoint(StrictSchema):
    """One thing that the learner should practise."""

    topic: str = Field(description="What to practise, in a few words.")
    reason: str = Field(description="Why, with reference to what the learner wrote or asked.")
    example: str = Field(description="A correct example sentence in Japanese.")
    exercise: str = Field(description="A short task that the learner can do right away.")
    sessions: list[int] = Field(description="The numbers of the sessions that show this.")


class LearningFocus(StrictSchema):
    """What the learner should concentrate on. The number of points is only stated in the prompt."""

    title: str = Field(description="The focus in at most 60 characters.")
    notification: str = Field(description="One sentence of at most 150 characters for a notification on the phone.")
    points: list[LearningPoint]
