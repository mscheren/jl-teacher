"""Compare the readings of the word analysis with the ones in reading_samples.py.

uv run python -m scripts.evaluate_readings

Sends no requests. Dates and numbers with counters are read by `number_readings`.
"""

import re
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from itertools import pairwise
from typing import NamedTuple, cast

from janome.tokenizer import Token, Tokenizer

from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.kana import contains_kanji, spoken_form, to_katakana
from jl_teacher.number_readings import NumberReading, number_readings
from scripts.reading_samples import DIFFICULT, SENTENCES

MARKED = re.compile(r"\{([^|}]+)\|([^}]+)\}")
IRREGULAR = {"来る": "クル"}  # the reading of the stem changes


class Word(NamedTuple):
    """A word of a text.

    Attributes:
        start: Its place in the text.
        end: The end of its place.
        reading: In Kana.
        is_confirmed: Whether a rule or the dictionary knows the reading.
    """

    start: int
    end: int
    reading: str
    is_confirmed: bool


class Result(NamedTuple):
    """A word of a sample with the reading that was found for it and for the words around it that belong together."""

    text: str
    expected: str
    found: str
    is_right: bool
    is_confirmed: bool


def parse(sample: str) -> tuple[str, dict[tuple[int, int], list[str]]]:
    """Read a sample.

    Args:
        sample: A sentence with marked words.

    Returns:
        The text and the possible readings by the places of the words.

    Raises:
        ValueError: If Kanji or digits are not marked.
    """
    text, position, readings = "", 0, {}
    for match in MARKED.finditer(sample):
        text += sample[position : match.start()]
        readings[len(text), len(text) + len(match[1])] = match[2].split("|")
        text += match[1]
        position = match.end()
    if any(map(_has_reading, MARKED.split(sample)[::3])):
        raise ValueError(f"Contains words without a reading: {sample}")
    return text + sample[position:], readings


def _has_reading(text: str) -> bool:
    """Whether a text contains Kanji or digits."""
    return contains_kanji(text) or any(map(str.isdecimal, text))


def compare(sample: str, words: Sequence[Word]) -> Iterator[Result]:
    """Compare the words of a text with a sample. Both can divide the text in different ways.

    Args:
        sample: A sentence with marked words.
        words: All words of its text.

    Yields:
        One result for every marked word.
    """
    text, readings = parse(sample)
    for (start, end), accepted in readings.items():
        parts = [word for word in words if word.start < end and start < word.end]
        first, last = parts[0].start, parts[-1].end
        edges = sorted({first, last, *(edge for place in readings for edge in place if first < edge < last)})
        pieces = [readings.get(place, [text[slice(*place)]]) for place in pairwise(edges)]
        pattern = "".join(f"(?:{'|'.join(map(spoken_form, piece))})" for piece in pieces)
        found = "".join(word.reading for word in parts)
        is_right = re.fullmatch(pattern, spoken_form(found)) is not None
        to_read = [word.is_confirmed for word in parts if _has_reading(text[word.start : word.end])]
        is_confirmed = bool(to_read) and all(to_read)
        yield Result(text[start:end], accepted[0], found, is_right, is_confirmed)


def base_reading(surface: str, reading: str, base: str) -> str:
    """The reading of the base form of an inflected word.

    Args:
        surface: The word in the text, for example 食べ.
        reading: Its reading, タベ.
        base: The base form, 食べる.

    Returns:
        The reading of the base form, タベル.
    """
    if base in IRREGULAR:
        return IRREGULAR[base]
    stem = next((i for i, pair in enumerate(zip(surface, base, strict=False)) if pair[0] != pair[1]), None)
    stem = min(len(surface), len(base)) if stem is None else stem
    ending = surface[stem:]
    return (reading[: -len(ending)] if ending else reading) + base[stem:]


def _rest(number: NumberReading, token: Word) -> Word | None:
    """What follows a number in the last token that it overlaps, for example 中 in 一日中. None if that is not clear."""
    spoken = to_katakana(number.reading)
    if token.start < number.start and token.end > number.start:
        return None
    for start in range(len(spoken)):
        if token.reading.startswith(spoken[start:]):
            return Word(number.end, token.end, token.reading[len(spoken) - start :], token.is_confirmed)
    return None


def _with_numbers(words: Sequence[Word], numbers: Iterable[NumberReading]) -> Iterator[Word]:
    """Replace the words that a number overlaps, unless the analysis found another word there, like 同一 before 人物."""
    words = list(words)
    for number in numbers:
        inside = [word for word in words if word.start < number.end and number.start < word.end]
        first, last = inside[0], inside[-1]
        rest = _rest(number, last) if last.end > number.end else None
        if first.start < number.start or (last.end > number.end and rest is None):
            continue
        found = [Word(*number, True), *([rest] if rest else [])]
        position = words.index(first)
        words[position : position + len(inside)] = found
    yield from words


def analyse(tokenizer: Tokenizer, dictionary: DefinitionDictionary, text: str) -> list[Word]:
    """Divide a text into words with readings.

    Args:
        tokenizer: The word analysis.
        dictionary: Confirms the readings.
        text: The text.

    Returns:
        All words. Dates and numbers with counters are read by rules.
    """
    words, position = [], 0
    for token in cast(Iterator[Token], tokenizer.tokenize(text)):
        start, position = position, position + len(token.surface)
        reading = token.surface if token.reading == "*" else token.reading
        base = base_reading(token.surface, reading, token.base_form)
        words.append(Word(start, position, reading, dictionary.has_reading(token.base_form, base)))
    return list(_with_numbers(words, number_readings(text)))


def evaluate(title: str, samples: Sequence[str], read: Callable[[str], Sequence[Word]]) -> float:
    """Print the wrong readings and the sums of some samples.

    Args:
        title: The name of the samples.
        samples: The sentences with marked words.
        read: Divides a text into words.

    Returns:
        The share of right readings.
    """
    print(f"\n{title}")
    results = []
    for sample in samples:
        for result in compare(sample, read(parse(sample)[0])):
            results.append(result)
            if not result.is_right:
                mark = ", confirmed" if result.is_confirmed else ""
                print(f"  {result.text}: {result.found} instead of {result.expected}{mark} ({parse(sample)[0]})")
    right = sum(result.is_right for result in results)
    confirmed = [result for result in results if result.is_confirmed]
    wrong = sum(not result.is_right for result in confirmed)
    print(f"  {right} of {len(results)} right ({right / len(results):.1%})")
    print(f"  {len(confirmed)} confirmed ({len(confirmed) / len(results):.1%}), {wrong} of them wrong")
    return right / len(results)


def main() -> int:
    """Evaluate both lists.

    Returns:
        Exit code 0.
    """
    tokenizer, dictionary = Tokenizer(), DefinitionDictionary()

    def read(text: str) -> list[Word]:
        return analyse(tokenizer, dictionary, text)

    evaluate("Ordinary sentences", SENTENCES, read)
    evaluate("Dates, counters and difficult words", DIFFICULT, read)
    return 0


if __name__ == "__main__":
    sys.exit(main())
