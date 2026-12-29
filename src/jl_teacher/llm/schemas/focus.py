"""Schema of the learning focus."""

from collections.abc import Sequence

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class LearningPoint(StrictSchema):
    """One thing that the learner should practise."""

    purpose = "One thing that the learner should practise."

    topic: str = Field(description="What to practise, in a few words.")
    reason: str = Field(description="Why, with reference to what the learner wrote or asked.")
    example: str = Field(description="A correct example sentence in Japanese.")
    exercise: str = Field(description="A short task that the learner can do right away.")
    sessions: list[int] = Field(description="The numbers of the sessions that show this.")


class WordToReview(StrictSchema):
    """A word of the dictionary that the learner should repeat. The app adds the entry."""

    purpose = "A word of the dictionary that the learner should repeat. The app adds the entry."

    session: int = Field(description="The number of the session with the word.")
    exercise: str = Field(description="A short task with the word.")


class ImpressionPoint(StrictSchema):
    """One thing to practise from the impressions."""

    purpose = "One thing to practise from the impressions."

    topic: str = Field(description="What to practise, in a few Japanese words.")
    reason: str = Field(description="Meaning and use in simple words.")
    example: str = Field(description="Another Japanese example sentence.")
    exercise: str = Field(description="A short task.")
    sessions: list[int] = Field(description="The numbers of the impressions that this is about.")


class LearningFocus(StrictSchema):
    """What the learner should concentrate on. The number of points is only stated in the prompt."""

    purpose = "What the learner should concentrate on. The number of points is only stated in the prompt."

    title: str = Field(description="The focus in at most 60 characters.")
    notification: str = Field(description="One sentence of at most 150 characters for a notification on the phone.")
    points: Sequence[LearningPoint]
    words: Sequence[WordToReview] = Field(description="Looked-up words to repeat. Empty if there are none.")
    impressions: Sequence[ImpressionPoint] = Field(description="Points about impressions. Empty if there are none.")


class SolvedPoint(LearningPoint):
    """See LearningPoint, for levels at which exercises have a solution."""

    solution: str = Field(description="The solution of the exercise.")


class SolvedWord(WordToReview):
    """See WordToReview, with a solution."""

    solution: str = Field(description="The solution of the exercise.")


class SolvedImpression(ImpressionPoint):
    """See ImpressionPoint, with a solution."""

    solution: str = Field(description="The solution of the exercise.")


class SolvedFocus(LearningFocus):
    """See LearningFocus, with solutions."""

    points: Sequence[SolvedPoint]
    words: Sequence[SolvedWord]
    impressions: Sequence[SolvedImpression]
