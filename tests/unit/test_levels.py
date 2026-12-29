"""Learner levels: the Kanji check, and what follows from a profile."""

from dataclasses import replace

import pytest

from jl_teacher.levels import DEFAULT_LEVEL, PROFILES, KanjiLimit
from jl_teacher.llm.language import JAPANESE, interface_language, language_policy

LIMIT = KanjiLimit("日本語", tolerance=1, is_listed=False)


@pytest.mark.parametrize(
    ("text", "source", "unknown"),
    [
        ("日本語をべんきょうします。", "", []),
        ("日本語を話す。", "", []),  # tolerated
        ("日本語を勉強します。", "", ["勉", "強"]),
        ("勉強、勉強。", "", ["勉", "強"]),
        ("日本語を勉強します。", "勉強", []),
        ("", "", []),
    ],
)
def test_unknown_kanji(text, source, unknown):
    assert LIMIT.unknown(text, source) == unknown


def test_level_is_the_default_until_one_is_chosen(settings):
    assert replace(settings, level=None).profile == PROFILES[DEFAULT_LEVEL]
    assert replace(settings, level="N5").profile == PROFILES["N5"]


@pytest.mark.parametrize("code", ["en", "ja"])
def test_language_of_explanations_follows_the_level(code):
    profile = PROFILES[DEFAULT_LEVEL]
    display_language = interface_language(code)
    assert language_policy(replace(profile, explains_in_japanese=True), code).explanation == JAPANESE
    policy = language_policy(replace(profile, explains_in_japanese=False), code)
    assert (policy.explanation, policy.interface) == (display_language, display_language)
