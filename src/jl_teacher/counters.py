"""Readings of numbers with a counter, which change the sounds of both. Numbers have at most eight digits."""

from collections.abc import Callable, Mapping

DIGIT_READINGS = ("", "いち", "に", "さん", "よん", "ご", "ろく", "なな", "はち", "きゅう")
UNIT_READINGS = {1000: "せん", 100: "ひゃく", 10: "じゅう"}
CHANGED_UNITS = {
    (3, 1000): "さんぜん",
    (8, 1000): "はっせん",
    (3, 100): "さんびゃく",
    (6, 100): "ろっぴゃく",
    (8, 100): "はっぴゃく",
}
# Endings of a number that are shortened before some consonants
SHORTENED = {"いち": "いっ", "はち": "はっ", "じゅう": "じゅっ", "ろく": "ろっ", "ゃく": "ゃっ"}
VOICED = str.maketrans("はひふへほ", "ばびぶべぼ")
HALF_VOICED = str.maketrans("はひふへほ", "ぱぴぷぺぽ")
DAYS = ("", "ついたち", "ふつか", "みっか", "よっか", "いつか", "むいか", "なのか", "ようか", "ここのか", "とおか")
THINGS = ("", "ひと", "ふた", "みっ", "よっ", "いつ", "むっ", "なな", "やっ", "ここの")


def _below_ten_thousand(number: int) -> str:
    reading = ""
    for unit, unit_reading in UNIT_READINGS.items():
        digit, number = divmod(number, unit)
        if digit:
            prefix = DIGIT_READINGS[digit] if digit > 1 else ""
            reading += CHANGED_UNITS.get((digit, unit), prefix + unit_reading)
    return reading + DIGIT_READINGS[number]


def _number(number: int) -> str:
    high, low = divmod(number, 10_000)
    thousands = "いっ" if high // 1000 == 1 else ""  # いっせんまん, but せんえん
    return (f"{thousands}{_below_ten_thousand(high)}まん" if high else "") + _below_ten_thousand(low)


def _with_last(number: int, last: Mapping[int, str]) -> str:
    """The reading of a number whose last digit is read in another way, for example 24 as にじゅうよ."""
    digit = number % 10
    return _number(number - digit) + last[digit] if digit in last else _number(number)


def _shorten(reading: str, endings: tuple[str, ...]) -> str:
    for ending in endings:
        if reading.endswith(ending):
            return reading.removesuffix(ending) + SHORTENED[ending]
    return reading


def _plain(counter: str, last: Mapping[int, str] | None = None) -> Callable[[int], str]:
    """A counter that does not change."""
    return lambda number: _with_last(number, last or {}) + counter


def _hard(counter: str, *, voiced: bool = False) -> Callable[[int], str]:
    """A counter with K: いっこ, ろっこ, はっこ, じゅっこ, with `voiced` also さんがい."""

    def _read(number: int) -> str:
        if voiced and number % 10 == 3:
            return _number(number) + counter.replace("か", "が", 1)
        return _shorten(_number(number), ("いち", "ろく", "はち", "じゅう", "ゃく")) + counter

    return _read


def _sharp(counter: str) -> Callable[[int], str]:
    """A counter with S or T: いっさつ, はっさつ, じゅっさつ."""
    return lambda number: _shorten(_number(number), ("いち", "はち", "じゅう")) + counter


def _breathed(counter: str, *, voiced: bool = True) -> Callable[[int], str]:
    """A counter with H: いっぽん, さんぼん, ろっぽん, without `voiced` さんぷん and よんぷん."""

    def _read(number: int) -> str:
        reading, digit = _number(number), number % 10
        if digit == 3 or (digit == 4 and not voiced) or (digit == 0 and reading.endswith(("せん", "まん"))):
            return reading + counter.translate(VOICED if voiced else HALF_VOICED)
        short = _shorten(reading, ("いち", "ろく", "はち", "じゅう", "ゃく"))
        return short + (counter.translate(HALF_VOICED) if short != reading else counter)

    return _read


def _people(number: int) -> str:
    return {1: "ひとり", 2: "ふたり"}.get(number) or _with_last(number, {4: "よ"}) + "にん"


def _days(number: int) -> str:
    """A day of the month. A duration differs only for one day, see `_duration`."""
    if number <= 10:
        return DAYS[number]
    if number == 20:
        return "はつか"
    if number % 10 == 4:
        return _number(number - 4) + "よっか"
    return _with_last(number, {7: "しち", 9: "く"}) + "にち"


def _duration(number: int) -> str:
    return "いちにち" if number == 1 else _days(number)


def _age(number: int) -> str:
    return "はたち" if number == 20 else _sharp("さい")(number)


HOURS = {4: "よ", 7: "しち", 9: "く"}
COUNTERS: Mapping[str, Callable[[int], str]] = {
    "月": _plain("がつ", HOURS | {4: "し"}),
    "日間": lambda number: _duration(number) + "かん",
    "日": _duration,
    "時間": _plain("じかん", HOURS),
    "時": _plain("じ", HOURS),
    "分間": lambda number: _breathed("ふん", voiced=False)(number) + "かん",
    "分": _breathed("ふん", voiced=False),
    "秒": _plain("びょう"),
    "年間": _plain("ねんかん", {4: "よ"}),
    "年": _plain("ねん", {4: "よ"}),
    "週間": _sharp("しゅうかん"),
    "泊": _breathed("はく", voiced=False),
    "人": _people,
    "名": _plain("めい"),
    "歳": _age,
    "才": _age,
    "匹": _breathed("ひき"),
    "本": _breathed("ほん"),
    "杯": _breathed("はい"),
    "包": _breathed("ほう", voiced=False),
    "個": _hard("こ"),
    "回": _hard("かい"),
    "階": _hard("かい", voiced=True),
    "冊": _sharp("さつ"),
    "枚": _plain("まい"),
    "台": _plain("だい"),
    "番": _plain("ばん"),
    "度": _plain("ど"),
    "円": _plain("えん", {4: "よ"}),
    "錠": _plain("じょう"),
    "つ": lambda number: THINGS[number] + "つ",
} | dict.fromkeys(("か月", "ヶ月", "ヵ月", "カ月", "ケ月", "箇月"), _hard("かげつ"))
