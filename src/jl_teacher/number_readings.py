"""Readings of dates and of numbers with counters, which neither a word analysis nor a dictionary knows reliably."""

import re
import unicodedata
from collections.abc import Iterator
from typing import NamedTuple

from jl_teacher.counters import COUNTERS

DIGITS = "〇一二三四五六七八九"
UNITS = {"千": 1000, "百": 100, "十": 10}
FULL_WIDTH = "０１２３４５６７８９，．："
MAX_NUMBER = 99_999_999
LIMITS = {"月": 12, "つ": 9, "日": 31, "時": 24}  # the highest numbers, otherwise MAX_NUMBER
NUMBER = r"(?:[0-9]+(?:,[0-9]{3})*|[〇一二三四五六七八九十百千]+)(?:万(?:[0-9]+|[一二三四五六七八九十百千]+)?)?"
# Not the rest of a longer number, of a time, of a range like 2、3日 or of a word like 第一, 同一 or 世界一
BEFORE = (
    r"(?<![0-9.,〇一二三四五六七八九十百千万第数何同唯統単均画])(?<![0-9]:)(?<!世界)(?<!日本)"
    r"(?<![0-9〇一二三四五六七八九十][、・〜～~ー－-])"
)
WITH_COUNTER = re.compile(
    rf"{BEFORE}(?P<number>{NUMBER})(?P<counter>{'|'.join(sorted(COUNTERS, key=len, reverse=True))})"
)
# Words that only look like a number with a counter, or are read in another way
EXCEPTIONS = re.compile(
    r"十分(?!間|ぐらい|くらい|ほど|前|後|おき|遅|かか)|一分の隙|五分五分|九分九厘|三分咲|[七八]分(?:袖|丈|目)|二分(?:[さしす]|化)|四分音符"
    rf"|{NUMBER}分の[0-9一二三四五六七八九十百千]"
    r"|一人(?:称|物)|二人(?:称|三脚)|三人称|[一二三四五六七八九十]+人前|一個人|一回り|一本気"
    r"|一月(?:ほど|半|前|後|以上|ぶり|くらい|ぐらい|余り|あまり)|五月(?:雨|晴|蠅)|三日月"
    r"|[三四]つ(?:葉|編|子|角|足|切|巴|ん這)|八つ(?:当|橋|裂)"
    r"|[1一]日(?:に(?![0-9一二三四五六七八九十何])|から|まで)"  # ついたち or いちにち
)
AFTER_MONTH = re.compile(r"月の?\s*$")
PARTS = "度割"  # 五分 is ごぶ after them


class NumberReading(NamedTuple):
    """A number with its counter. The part text[start:end] is read as `reading` in Hiragana."""

    start: int
    end: int
    reading: str


def _value(text: str) -> int | None:
    """The number, None if it is written in an unusual way or only approximate like 二三."""
    high, separator, low = text.partition("万")
    if separator:
        thousands, rest = _value(high), _value(low) if low else 0
        return None if thousands is None or rest is None else thousands * 10_000 + rest
    if text.isascii():
        return int(text.replace(",", ""))
    if not set(text) & set(UNITS):
        is_exact = len(text) in (1, 4) or "〇" in text  # four digits are a year
        return int("".join(str(DIGITS.index(char)) for char in text)) if is_exact else None
    total, digit = 0, None
    for char in text:
        if char in UNITS:
            total += (1 if digit is None else digit) * UNITS[char]
            digit = None
        elif digit is not None:
            return None
        else:
            digit = DIGITS.index(char)
    return total + (digit or 0)


def number_readings(text: str) -> Iterator[NumberReading]:
    """Find the dates and the numbers with a counter in a text.

    Args:
        text: A Japanese text.

    Yields:
        Their places and readings. What has another or more than one reading, like 十分, is left out.

    Example:
        >>> [reading for _, _, reading in number_readings("4月1日に子犬が六匹、２０日に3匹。")]
        ['しがつ', 'ついたち', 'ろっぴき', 'はつか', 'さんびき']
    """
    # Full-width digits become normal ones. Other characters are kept, so that the places stay the same.
    plain = "".join(unicodedata.normalize("NFKC", char) if char in FULL_WIDTH else char for char in text)
    words = {index for match in EXCEPTIONS.finditer(plain) for index in range(*match.span())}
    for match in WITH_COUNTER.finditer(plain):
        number, counter = _value(match["number"]), match["counter"]
        if not number or number > LIMITS.get(counter, MAX_NUMBER):
            continue
        is_first_day = counter == "日" and number == 1 and AFTER_MONTH.search(plain, 0, match.start())
        is_part = counter == "分" and plain[: match.start()].endswith(tuple(PARTS))
        if not is_first_day and (is_part or match.start() in words):
            continue
        yield NumberReading(match.start(), match.end(), "ついたち" if is_first_day else COUNTERS[counter](number))
