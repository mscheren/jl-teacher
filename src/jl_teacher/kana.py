"""Character helpers for the detection of Kanji and Japanese text and for Kana conversion."""

import re
import unicodedata

HIRAGANA_START = 0x3041  # ぁ
HIRAGANA_END = 0x3096  # ゖ
KATAKANA_START = 0x30A1  # ァ
KATAKANA_END = 0x30FC  # ー (includes ・ and the long vowel mark)
HALFWIDTH_KATAKANA_START = 0xFF66  # ｦ
HALFWIDTH_KATAKANA_END = 0xFF9F  # ﾟ
KUN_SEPARATORS = ".-"  # okurigana separator and prefix/suffix marker in dictionary notation
KATAKANA_OFFSET = 0x60  # distance between a hiragana and its katakana code point

# CJK Unified Ideographs, Extension A, Compatibility Ideographs and Extension B (supplementary plane)
KANJI_RANGES = ((0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0xF900, 0xFAFF), (0x20000, 0x2A6DF))

FOREIGN_WORDS = re.compile(
    r"(?!(?:Web|Mac|Wii)(?![a-z]))[A-Za-zÀ-ɏ][a-zß-ɏ]{2}|[A-Za-z]{2,}\s+[A-Za-z]{2,}|[A-Z]{6}"
    r"|[\u0370-\u03ff]{3}|[\u0400-\u1fff\uac00-\ud7af]{2}"  # Greek (αβ線), then Cyrillic, Thai, Hangul and others
)
LATIN = re.compile(r"[A-Za-zÀ-ɏ]")
QUOTED = re.compile(
    r"「[^「」]*」|『[^『』]*』|“[^“”]*”|„[^„“]*“|«[^«»]*»|\"[^\"]*\"|‘[^‘’]*’"
    r"|(?<!\w)'(?=[ぁ-ゖァ-ヺ\u4e00-\u9fff])[^']*'"  # only before Japanese, because it is also an apostrophe
)
JAPANESE_CHARSET = "euc_jis_2004"  # JIS X 0213, contains all Kanji in common use
MIN_JAPANESE_SHARE = 0.3  # of all letters; the rest can be words of other languages
MIN_KANA_SHARE = 0.15  # of Kana and Kanji, less is Chinese


def is_kanji(char: str) -> bool:
    """Whether a text is a single Kanji.

    Args:
        char: The text to check.

    Returns:
        True for one CJK ideograph.
    """
    if len(char) != 1:
        return False
    code = ord(char)
    return any(start <= code <= end for start, end in KANJI_RANGES)


def contains_kanji(text: str) -> bool:
    """Whether a text contains Kanji.

    Args:
        text: The text to check.

    Returns:
        True for at least one Kanji.
    """
    return any(is_kanji(char) for char in text)


def is_kana(char: str) -> bool:
    """Whether a text is a single Hiragana or Katakana character.

    Args:
        char: The text to check.

    Returns:
        True for one character, also in half width.
    """
    if len(char) != 1:
        return False
    return (
        HIRAGANA_START <= ord(char) <= HIRAGANA_END
        or KATAKANA_START <= ord(char) <= KATAKANA_END
        or HALFWIDTH_KATAKANA_START <= ord(char) <= HALFWIDTH_KATAKANA_END
    )


def contains_japanese(text: str) -> bool:
    """Whether a text contains Japanese characters. Chinese text qualifies as well.

    Args:
        text: The text to check.

    Returns:
        True for at least one Kana or Kanji.
    """
    return any(is_kana(char) or is_kanji(char) for char in text)


def contains_chinese(text: str) -> bool:
    """Whether a text contains characters that only Chinese uses.

    Args:
        text: The text to check.

    Returns:
        True for at least one, for example a simplified character. Chinese texts without one are not recognized.

    Example:
        >>> contains_chinese("请注意安全。"), contains_chinese("安全に注意。")
        (True, False)
    """
    kanji = "".join(filter(is_kanji, text))
    return kanji.encode(JAPANESE_CHARSET, "ignore").decode(JAPANESE_CHARSET) != kanji


def quoted_japanese(text: str) -> str:
    """The part of a text that can quote Japanese words written in Kanji.

    Args:
        text: The text.

    Returns:
        The passages in quotation marks for a Chinese text, whose own words can look the same. Otherwise the whole text.
    """
    return "\n".join(QUOTED.findall(text)) if contains_chinese(text) else text


def without_quotes(text: str) -> str:
    """Remove the passages in quotation marks, which can be in another language than the text.

    Args:
        text: The text.

    Returns:
        The rest. The unchanged text if the rest contains no letters.
    """
    rest = QUOTED.sub(" ", text)
    return rest if any(map(str.isalpha, rest)) else text


def is_japanese_text(text: str, min_kana_share: float = MIN_KANA_SHARE) -> bool:
    """Whether a text is written in Japanese.

    Args:
        text: The text to check.
        min_kana_share: The least share of Kana in Kana and Kanji.

    Returns:
        True if enough of its letters outside of quotation marks are Kana, or Kana and Kanji.

    Example:
        >>> is_japanese_text("「station」は駅という意味です。")
        True
        >>> is_japanese_text("The particle は marks the topic.")
        False
    """
    rest = without_quotes(text)
    letters = [char for char in rest if char.isalpha()]
    kana = sum(map(is_kana, letters))
    japanese = kana + sum(map(is_kanji, letters))
    has_enough = kana > 0 and kana >= min_kana_share * japanese and japanese >= MIN_JAPANESE_SHARE * len(letters)
    return has_enough and not contains_chinese(rest)


def to_katakana(text: str) -> str:
    """Convert Hiragana to Katakana.

    Args:
        text: The text to convert.

    Returns:
        The text with all other characters unchanged.

    Example:
        >>> to_katakana("にほんご")
        'ニホンゴ'
    """
    return "".join(
        chr(ord(char) + KATAKANA_OFFSET) if HIRAGANA_START <= ord(char) <= HIRAGANA_END else char for char in text
    )


def spoken_form(text: str) -> str:
    """The text without differences that nobody hears: punctuation, spaces, width, Hiragana or Katakana.

    Args:
        text: The text.

    Returns:
        Its letters and digits, for comparisons.

    Example:
        >>> spoken_form("はい、 どうぞ！") == spoken_form("ハイどうぞ。")
        True
    """
    return "".join(filter(str.isalnum, to_katakana(unicodedata.normalize("NFKC", text))))


def is_katakana_reading(text: str) -> bool:
    """Whether a text is an on'yomi in Katakana.

    Args:
        text: The text to check, for example "キョウ".

    Returns:
        True if it is not empty and only contains Katakana.
    """
    return bool(text) and all(KATAKANA_START <= ord(char) <= KATAKANA_END for char in text)


def is_hiragana_reading(text: str) -> bool:
    """Whether a text is a kun'yomi or nanori in Hiragana.

    Args:
        text: The text to check, for example "た.べる".

    Returns:
        True if it contains Hiragana and otherwise only "." or "-".
    """
    return any(HIRAGANA_START <= ord(char) <= HIRAGANA_END for char in text) and all(
        HIRAGANA_START <= ord(char) <= HIRAGANA_END or char in KUN_SEPARATORS for char in text
    )


def contains_foreign_words(text: str) -> bool:
    """Whether a text contains words in a foreign script.

    Args:
        text: The text to check.

    Returns:
        True for foreign words. Abbreviations and units are none (CD, km, Tシャツ).
    """
    return FOREIGN_WORDS.search(unicodedata.normalize("NFKC", text)) is not None


def is_only_japanese(text: str) -> bool:
    """Whether a text is written in Japanese without foreign words.

    Args:
        text: The text to check.

    Returns:
        True if both apply.
    """
    return is_japanese_text(text) and not contains_foreign_words(text)


def contains_foreign_letters(text: str) -> bool:
    """Stricter than `contains_foreign_words`, because a translation can have two letters (go).

    Args:
        text: The text to check.

    Returns:
        True for a foreign word or any Latin letter.
    """
    return LATIN.search(unicodedata.normalize("NFKC", text)) is not None or contains_foreign_words(text)
