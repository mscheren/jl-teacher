"""Schemas of the image recognition and the name inference."""

from pydantic import Field

from jl_teacher.llm.schemas.base import StrictSchema


class Segment(StrictSchema):
    """A word or punctuation mark as written in the image."""

    purpose = "A word or punctuation mark as written in the image."

    text: str = Field(description="The word exactly as written in the image (Kanji, Kana, punctuation).")
    reading: str = Field(
        description="Reading of this word as used in this context, written in Katakana. Empty for punctuation."
    )


class Line(StrictSchema):
    """One line of text in reading order."""

    purpose = "One line of text in reading order."

    segments: list[Segment]


class KanjiInfo(StrictSchema):
    """Dictionary information for one distinct Kanji character."""

    purpose = "Dictionary information for one distinct Kanji character."

    character: str = Field(description="The single Kanji character.")
    meanings: list[str] = Field(description="English meanings of the character, most common first.")
    onyomi: list[str] = Field(description="All on'yomi readings in Katakana. Empty list if none.")
    kunyomi: list[str] = Field(
        description="All kun'yomi readings in Hiragana, okurigana separated by a dot (e.g. た.べる). Empty if none."
    )
    nanori: list[str] = Field(description="Name readings (nanori) in Hiragana. Empty list if none.")


class KanjiRecognition(StrictSchema):
    """Recognition result of one image."""

    purpose = "Recognition result of one image."

    contains_japanese_kanji: bool = Field(
        description="True only if the image shows Japanese writing that contains at least one Kanji character."
    )
    title: str = Field(
        description="Short title (max. 6 words) naming the specific content of the image, never a generic "
        "phrase such as 'Image with Japanese text'."
    )
    lines: list[Line] = Field(description="All Japanese text lines in reading order. Empty if no Kanji.")
    kanji: list[KanjiInfo] = Field(
        description="One entry per distinct Kanji character appearing in the text, in order of first appearance."
    )


class TranslatedRecognition(KanjiRecognition):
    """See KanjiRecognition, with a translation."""

    translation: str = Field(description="Translation of the whole text. Empty if no Kanji.")


class SessionTitle(StrictSchema):
    """A short name for a Kanji session."""

    purpose = "A short name for a Kanji session."

    title: str = Field(description="Short title, max. 6 words, no quotes.")
