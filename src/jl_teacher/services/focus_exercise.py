"""Checks of the exercises in the learning focus."""

import re

from jl_teacher.kana import contains_foreign_words, contains_japanese, is_kana, is_kanji

NO_SOLUTION = "the exercise has no solution."
SOLUTION_IN_EXERCISE = "the exercise already contains its solution."
SOLUTION_IN_EXAMPLE = "the example already contains the solution of the exercise."

MIN_DISTINCT_LENGTH = 3  # a shorter solution like a particle can be part of any word
WORD = re.compile(r"[一-龠々]{2}")  # short, but only part of another word with more Kanji
REMARK = re.compile(r"[(（][^()（）]*[)）]")
EDGES = " 　。．.、,！!？?「」『』\"'"
CHOICE = "/／|｜"
SEPARATOR = re.compile(r"[/／|｜・、,，]")
IN_BRACKETS = re.compile(r"[(（]([^()（）]+)[)）]")
QUOTED = r"[「『]([^「」『』]+)[」』]"
QUOTED_LIST = re.compile(rf"{QUOTED}(?:[^「」『』。．.？！?!]{{0,4}}{QUOTED})+")  # between them for example "or" or か


def _is_japanese(char: str) -> bool:
    return is_kana(char) or is_kanji(char)


def _without_choices(text: str, solution: str) -> str:
    """Leave out lists of possible answers that contain the solution."""

    def _without(match: re.Match[str], items: list[str]) -> str:
        is_choice = len(items) > 1 and solution in (item.strip(EDGES) for item in items)
        return "()" if is_choice else match[0]

    text = IN_BRACKETS.sub(lambda match: _without(match, SEPARATOR.split(match[1])), text)
    return QUOTED_LIST.sub(lambda match: _without(match, re.findall(QUOTED, match[0])), text)


def _is_distinct(solution: str, neighbours: str) -> bool:
    """Whether the solution is a word of its own between these characters."""
    if WORD.fullmatch(solution):
        return not any(map(is_kanji, neighbours))
    return len(solution) >= MIN_DISTINCT_LENGTH or not any(map(_is_japanese, neighbours))


def _contains(text: str, solution: str) -> bool:
    """Whether a text gives away the solution. One of several choices does not."""
    text = _without_choices("".join(text.split()), solution)
    for match in re.finditer(re.escape(solution), text):
        before, after = text[: match.start()].rstrip(EDGES)[-1:], text[match.end() :].lstrip(EDGES)[:1]
        if (before and before in CHOICE) or (after and after in CHOICE):
            continue
        neighbours = text[max(match.start() - 1, 0) : match.start()] + text[match.end() : match.end() + 1]
        if _is_distinct(solution, neighbours):
            return True
    return False


def exercise_problems(exercise: str, solution: str, example: str) -> list[str]:
    """Find exercises that a learner cannot use. Only solutions in Japanese are compared with the texts.

    Args:
        exercise: The task.
        solution: Its solution, empty if it is missing.
        example: The example sentence, which the learner sees together with the exercise.

    Returns:
        NO_SOLUTION, or SOLUTION_IN_EXERCISE and SOLUTION_IN_EXAMPLE as far as they apply.

    Example:
        >>> exercise_problems("Connect with another adjective: 親切で", "親切で", "静かで広いです。")
        ['the exercise already contains its solution.']
        >>> exercise_problems("Choose: 学校 (に / を) 行く", "に", "駅に行きます。")
        []
    """
    if not solution.strip():
        return [NO_SOLUTION]
    answer = "".join(REMARK.sub("", solution).split()).strip(EDGES)
    if not contains_japanese(answer) or contains_foreign_words(answer):
        return []
    places = ((exercise, SOLUTION_IN_EXERCISE), (example, SOLUTION_IN_EXAMPLE))
    return [problem for text, problem in places if _contains(text, answer)]
