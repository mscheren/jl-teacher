"""Schema of the search for a word by its description."""

from collections.abc import Sequence

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class Word(StrictSchema):
    """A word that fits the description."""

    purpose = "A word that fits the description."

    term: str = Field(description="Word or expression in its dictionary form and usual spelling.")
    reading: str = Field(description="Reading of the whole term in Kana.")
    definition: str = Field(description="Definition in Japanese, one or two short sentences.")
    example: str = Field(description="A short Japanese sentence that contains the term.")


class ExplainedWord(Word):
    """See Word, for levels at which the model explains the word."""

    explanation: str = Field(description="What helps the learner to understand and use the term.")


class TranslatedWord(ExplainedWord):
    """See ExplainedWord, with a translation."""

    example_translation: str = Field(description="Translation of example.")


class Lookup(StrictSchema):
    """The words that fit a description, the best one first."""

    purpose = "The words that fit a description, the best one first."

    is_understood: bool = Field(description="False only if the message describes nothing.")
    entries: Sequence[Word] = Field(description="Empty if is_understood is false.")


class ExplainedLookup(Lookup):
    """See Lookup, for levels at which the model explains the words."""

    entries: Sequence[ExplainedWord]


class TranslatedLookup(ExplainedLookup):
    """See ExplainedLookup, with translations."""

    entries: Sequence[TranslatedWord]
