"""Tests for the checks of the exercises in the learning focus."""

import pytest

from jl_teacher.services.focus_exercise import (
    NO_SOLUTION,
    SOLUTION_IN_EXAMPLE,
    SOLUTION_IN_EXERCISE,
    exercise_problems,
)


@pytest.mark.parametrize(
    ("exercise", "solution", "example"),
    [
        ("Put this adjective into the past: 忙しい", "忙しかった", "きのうは楽しかった。"),
        ("Fill in the particle: 漢字 ( ) 読むことができます。", "を", "私は日本語を話すことができます。"),
        ("Choose the particle: おばさん (に / を) あいたい", "に", "ともだちに あいます。"),
        ("Choose the verb: 剣道を五年間 (しています/します).", "しています", "本を読んでいます。"),
        ("Choose: 「食べます」/「食べました」", "食べました。", "水を飲みました。"),
        ("Correct the sentence: 二時間がかかります。", "二時間かかります", "駅まで歩きます。"),
        ("Put into the right order: 読む・本・を", "本を読む", "水を飲む。"),
        ("Translate 口話.", "lip reading (口話)", "口話で話がわかる。"),
        ("Write in Kanji: みず", "水", "水曜日に行きます。"),
        ("「は」か「が」を選んでください。", "は", "学校に行く。"),
        ("Choose 「に」 or 「を」.", "に", "水を飲む。"),
        ("Choose: 駅 (に, を) 行く", "に", "水を飲む。"),
        ("Choose: 本を読んで (しています・います)", "います", "水を飲む。"),
        ("どちらが正しいですか。「元気です」「元気だです」", "元気です", "水を飲む。"),
        ("Translate: Japan", "日本", "日本語を話します。"),
    ],
)
def test_usable_exercises(exercise, solution, example):
    assert exercise_problems(exercise, solution, example) == []


@pytest.mark.parametrize(
    ("exercise", "solution", "example", "problems"),
    [
        ("Fill in the particle: 駅 ( ) 行く", " ", "学校に行く。", [NO_SOLUTION]),
        ("Connect 「親切で」 with another adjective.", "親切で", "静かで広いです。", [SOLUTION_IN_EXERCISE]),
        ("Say it politely: わたしは きます。", "きます", "すこし わかります。", [SOLUTION_IN_EXERCISE]),
        ("Add a deadline: 来週までに出してください。", "来週までに 出してください", "はい。", [SOLUTION_IN_EXERCISE]),
        ("What is the Kanji 「水」 in this word?", "水", "お茶です。", [SOLUTION_IN_EXERCISE]),
        ("Translate: take care", "からだにきをつけて（ね）", "からだに きをつけて ください。", [SOLUTION_IN_EXAMPLE]),
        ("Translate: here you are", "どうぞ", "どうぞ。", [SOLUTION_IN_EXAMPLE]),
        ("Repeat: どうぞ", "どうぞ", "どうぞ。", [SOLUTION_IN_EXERCISE, SOLUTION_IN_EXAMPLE]),
        ("Translate: preparation", "準備", "旅行の準備をします。", [SOLUTION_IN_EXAMPLE]),
        ("Change 「親切で」. Use 「優しい」.", "親切で", "水を飲む。", [SOLUTION_IN_EXERCISE]),
        ("Say 親切で (friendly, kind)", "親切で", "水を飲む。", [SOLUTION_IN_EXERCISE]),
    ],
)
def test_broken_exercises(exercise, solution, example, problems):
    assert exercise_problems(exercise, solution, example) == problems
