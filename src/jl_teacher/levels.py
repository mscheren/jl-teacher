"""What the app does differently for each learner level (JLPT)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, get_args

from jl_teacher import level_kanji
from jl_teacher.kana import is_kanji

Level = Literal["N5", "N4", "N3", "N2", "N1"]
LEVELS: tuple[Level, ...] = get_args(Level)
DEFAULT_LEVEL: Level = "N2"  # until the learner chooses one, for example for reminders


@dataclass(frozen=True)
class KanjiLimit:
    """The Kanji in texts for the learner.

    Attributes:
        known: The ones that the learner knows. Words with others are written in Kana.
        tolerance: How many different others a text can have, for example in names.
        is_listed: Whether the prompts contain `known`.
    """

    known: str
    tolerance: int
    is_listed: bool

    def unknown(self, text: str, source: str = "") -> list[str]:
        """The Kanji that the learner does not know.

        Args:
            text: A text of the model.
            source: Texts that the learner has already seen, whose Kanji are allowed.

        Returns:
            Every Kanji once. Empty if there are not more than tolerated.
        """
        allowed = {*self.known, *source}
        found = [char for char in dict.fromkeys(text) if is_kanji(char) and char not in allowed]
        return found if len(found) > self.tolerance else []


@dataclass(frozen=True)
class SummaryLimits:
    """How much the summary of a conversation contains.

    Attributes:
        per_category: The most corrections of a category with errors.
        unnatural: The most corrections of phrases that are correct but unnatural.
        corrections: The most corrections altogether, None without a limit.
        expressions: The most expressions to try.
    """

    per_category: int
    unnatural: int
    corrections: int | None
    expressions: int


@dataclass(frozen=True)
class LevelProfile:  # pylint: disable=too-many-instance-attributes  # one per difference
    """How the app teaches at one level.

    Attributes:
        name: The level.
        explains_in_japanese: False: explanations and answers in chats are in the language of the interface.
        help: What the learner gets for a Japanese sentence: a translation, or the same in easier words.
        is_help_open: False: the help is shown after a tap.
        replies: What is suggested as an answer in a conversation.
        speaking_rate: Difference to the normal speed in percent.
        kanji: None: no limit.
        summary: Limits for the summary of a conversation.
        listed_corrections: How many corrections are explained below a text. The others only after a tap.
        max_words: The most words that the dictionary finds.
        explains_words: Whether the model explains a word in addition to the definition.
        visible_definitions: The definitions that are shown at once, None for all.
        reading: The script of the readings above a text.
        is_reading_open: False: the readings are shown after a tap.
        has_solutions: Whether the exercises of the learning focus have a solution.
    """

    name: Level
    explains_in_japanese: bool = True
    help: Literal["translation", "paraphrase"] | None = None
    is_help_open: bool = False
    replies: Literal["sentences", "keywords"] | None = None
    speaking_rate: int = 0
    kanji: KanjiLimit | None = None
    summary: SummaryLimits = SummaryLimits(per_category=5, unnatural=5, corrections=None, expressions=3)
    listed_corrections: int = 0
    max_words: int = 3
    explains_words: bool = True
    visible_definitions: int | None = 3
    reading: Literal["hiragana", "katakana"] = "katakana"
    is_reading_open: bool = True
    has_solutions: bool = False

    @property
    def template(self) -> str:
        """The template with the guidance for the model."""
        return f"levels/{self.name.lower()}.j2"


PROFILES: Mapping[Level, LevelProfile] = {
    "N5": LevelProfile(
        name="N5",
        explains_in_japanese=False,
        help="translation",
        is_help_open=True,
        replies="sentences",
        speaking_rate=-25,
        kanji=KanjiLimit(level_kanji.N5, tolerance=1, is_listed=True),
        summary=SummaryLimits(per_category=2, unnatural=0, corrections=3, expressions=2),
        listed_corrections=3,
        max_words=2,
        visible_definitions=1,
        reading="hiragana",
        has_solutions=True,
    ),
    "N4": LevelProfile(
        name="N4",
        explains_in_japanese=False,
        help="translation",
        replies="keywords",
        speaking_rate=-15,
        kanji=KanjiLimit(level_kanji.N5 + level_kanji.N4, tolerance=1, is_listed=True),
        summary=SummaryLimits(per_category=3, unnatural=1, corrections=5, expressions=3),
        max_words=2,
        visible_definitions=2,
        reading="hiragana",
        has_solutions=True,
    ),
    "N3": LevelProfile(
        name="N3",
        help="paraphrase",
        speaking_rate=-8,
        kanji=KanjiLimit(level_kanji.N5 + level_kanji.N4 + level_kanji.N3, tolerance=3, is_listed=False),
        summary=SummaryLimits(per_category=3, unnatural=3, corrections=None, expressions=3),
        has_solutions=True,
    ),
    "N2": LevelProfile(name="N2", explains_words=False),
    "N1": LevelProfile(name="N1", speaking_rate=10, visible_definitions=None, is_reading_open=False),
}
