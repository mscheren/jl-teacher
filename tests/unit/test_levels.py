"""Learner levels: the Kanji check, and what follows from a profile."""

from dataclasses import replace

import pytest

from jl_teacher.levels import DEFAULT_LEVEL, PROFILES, KanjiLimit
from jl_teacher.llm.language import JAPANESE, OutputLanguage, interface_language, language_policy
from jl_teacher.services.level_check import kanji_problem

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


def test_texts_that_can_quote_japanese_are_checked_for_kanji():
    level = replace(PROFILES[DEFAULT_LEVEL], kanji=LIMIT)
    texts = ["勉学", "強い"]
    problem = kanji_problem(level, texts)
    assert problem
    assert "勉, 学, 強" in problem
    assert kanji_problem(level, texts, source="勉強") is None
    assert kanji_problem(level, texts, language=interface_language("en")) == problem
    assert kanji_problem(level, texts, language=OutputLanguage("Chinese", "你", bool, has_kanji=True)) is None
    assert kanji_problem(replace(level, kanji=None), texts) is None


@pytest.mark.parametrize(
    ("help_", "code", "has_translation"),
    [("translation", "en", True), ("translation", "ja", False), ("paraphrase", "en", False)],
)
def test_translations(help_, code, has_translation):
    profile = replace(PROFILES[DEFAULT_LEVEL], help=help_)
    assert (language_policy(profile, code).translation is not None) == has_translation
