"""The points of a learning focus, made of stored content or by the model.

If explanations are Japanese, a word is only explained by its stored entry, because the model could translate it.
"""

import re
from collections.abc import Mapping, Sequence

from jl_teacher.kana import (
    contains_foreign_letters,
    contains_kanji,
    is_japanese_text,
    is_kana,
    is_kanji,
    is_only_japanese,
    quoted_japanese,
    to_katakana,
)
from jl_teacher.llm.language import JAPANESE, LanguagePolicy
from jl_teacher.llm.schemas.focus import SolvedWord, WordToReview
from jl_teacher.repository.focus import FocusPoint
from jl_teacher.repository.learning import Mistake, SessionFacts, WordFacts
from jl_teacher.services.focus_impressions import impressions_of, is_quoted, stored_point

Words = Mapping[int, WordFacts]  # by session


def words_of(facts: Sequence[SessionFacts]) -> Words:
    """The sessions of the dictionary.

    Args:
        facts: What the learner did, by session.

    Returns:
        The words by session.
    """
    return {session["session"]: session["word"] for session in facts if session["word"]}


def word_point(session: int, word: WordFacts) -> FocusPoint:
    """A point with the stored entry of a word.

    Args:
        session: The id of the session.
        word: The stored entry.

    Returns:
        The point without an exercise.
    """
    explanation = word["explanation"]
    reason = " ".join(filter(None, [word["definitions"], explanation]))
    return {
        "topic": word["term"],
        "reason": explanation if explanation and not is_only_japanese(explanation) else reason,
        "example": word["example"],
        "exercise": "",
        "sessions": [session],
    }


def mistake_point(mistake: Mistake, sessions: Sequence[int]) -> FocusPoint:
    """A point with a stored correction.

    Args:
        mistake: The stored correction.
        sessions: The sessions that contain it.

    Returns:
        The point without an example and an exercise.
    """
    return {
        "topic": f"{mistake['original'] or '-'} → {mistake['corrected'] or '-'}",
        "reason": mistake["explanation"],
        "example": "",
        "exercise": "",
        "sessions": list(dict.fromkeys(sessions)),
    }


def named_point(facts: SessionFacts) -> FocusPoint:
    """A point that only names a session.

    Args:
        facts: The session.

    Returns:
        The point, which only has a topic.
    """
    return {"topic": facts["name"], "reason": "", "example": "", "exercise": "", "sessions": [facts["session"]]}


def _names(text: str, word: WordFacts) -> bool:
    """True if a text contains a word, also inflected or in Kana. A single Kana is not enough, it can be a particle."""
    text = to_katakana(text)
    japanese = quoted_japanese(text)
    has_ending = is_kana(word["term"][-1])  # that can change
    for name in map(to_katakana, (word["term"], word["reading"])):
        ending = "".join(filter(is_kana, name))
        stem = name.rstrip(ending) if contains_kanji(name) else name[:-1] if has_ending else name
        if len(name) > 2 and name in (text if any(map(is_kana, name)) else japanese):
            return True
        for part, can_continue in ((name, False), (stem, has_ending and not contains_kanji(name))):
            if len(part) < 2 and not contains_kanji(part):
                continue
            is_same_script = is_kana if is_kana(part[-1]) else is_kanji  # 々 is neither
            searched = text if any(map(is_kana, part)) else japanese
            for match in re.finditer(re.escape(part), searched):
                before, after = searched[: match.start()][-1:], searched[match.end() :][:1]
                is_start = contains_kanji(part) or not is_kana(before)
                if is_start and (can_continue or len(part) > 2 or not is_same_script(after)):
                    return True
    return False


def _is_usable(text: str, languages: LanguagePolicy) -> bool:
    if languages.explanation == JAPANESE:
        return is_japanese_text(text) and not contains_foreign_letters(text)
    return languages.explanation.accepts(text)


def _word_points(chosen: Sequence[WordToReview], words: Words, languages: LanguagePolicy) -> list[FocusPoint]:
    """One point for each chosen word, also if it was looked up several times."""
    points: dict[tuple[str, str], FocusPoint] = {}
    for choice in chosen:
        if word := words.get(choice.session):
            point = points.setdefault((word["term"], word["reading"]), word_point(choice.session, word))
            if choice.session not in point["sessions"]:
                point["sessions"].append(choice.session)
            exercise = choice.exercise.strip()
            if not point["exercise"] and _is_usable(exercise, languages):
                point["exercise"] = exercise
                solution = choice.solution.strip() if isinstance(choice, SolvedWord) else ""
                if solution and (languages.explanation != JAPANESE or not contains_foreign_letters(solution)):
                    point["solution"] = solution
    return list(points.values())


def _correction(point: FocusPoint, facts: Sequence[SessionFacts], used: Sequence[FocusPoint]) -> FocusPoint | None:
    """The stored correction that a point of the model is about, preferably one that it quotes."""
    text = "\n".join((point["topic"], point["reason"], point["exercise"]))
    mistakes = [
        (mistake, session["session"])
        for session in facts
        if session["session"] in point["sessions"]
        for mistake in session["mistakes"]
    ]
    mistakes.sort(
        key=lambda item: not any(item[0][name] and item[0][name] in text for name in ("original", "corrected"))
    )
    points = (mistake_point(mistake, [session]) for mistake, session in mistakes)
    return next((new for new in points if new not in used), None)


def _text(point: FocusPoint, explained: set[int]) -> str:
    """The parts of a point that could translate a word. `explained` are the sessions with words and impressions."""
    texts = [point["topic"], point["reason"], point["exercise"]]
    has_no_other_source = explained.issuperset(point["sessions"])
    # Other Japanese examples and solutions use words by chance
    texts += [
        text
        for text in (point["example"], point.get("solution", ""))
        if has_no_other_source or not is_only_japanese(text)
    ]
    return "\n".join(texts)


def checked_points(
    points: Sequence[FocusPoint],
    chosen: Sequence[WordToReview],
    facts: Sequence[SessionFacts],
    languages: LanguagePolicy,
) -> list[FocusPoint]:
    """The points of the model, then the chosen words.

    If explanations are Japanese, a point that could explain a word or an impression in another language is replaced by
    the stored content.

    Args:
        points: The points of the model.
        chosen: The words that the model chose.
        facts: What the learner did, by session.
        languages: The languages for the learner.

    Returns:
        The points for the report.
    """
    words, impressions = words_of(facts), impressions_of(facts)
    if languages.explanation != JAPANESE:
        return [*points, *_word_points(chosen, words, languages)]
    checked: list[FocusPoint] = []
    replaced: list[WordToReview] = []
    for point in points:
        text = _text(point, {*words, *impressions})
        about = [session for session, word in words.items() if session in point["sessions"] or _names(text, word)]
        is_japanese = is_only_japanese(point["reason"]) and not contains_foreign_letters(text)
        shown = [
            stored_point(session, impression)
            for number, session in impressions.items()
            if (impression := session["impression"])
            and (number in point["sessions"] or is_quoted(text, point["topic"], impression))
        ]
        if is_japanese or not (about or shown):
            checked.append(point)
            continue
        if correction := _correction(point, facts, checked):
            checked.append(correction)
        checked += [new for new in shown if new not in checked]
        replaced += [WordToReview(session=session, exercise="") for session in about]
    return checked + _word_points([*chosen, *replaced], words, languages)


def is_safe_summary(text: str, points: Sequence[FocusPoint], facts: Sequence[SessionFacts]) -> bool:
    """Whether a title or notification cannot translate a word or an impression.

    Args:
        text: The title or notification.
        points: The points that it summarizes.
        facts: What the learner did, by session.

    Returns:
        False if it has to be replaced.
    """
    words, impressions = words_of(facts), impressions_of(facts)
    is_shown = any(session in words or session in impressions for point in points for session in point["sessions"])
    quoted = (session["impression"] for session in impressions.values() if session["impression"])
    return (is_only_japanese(text) and not contains_foreign_letters(text)) or not (
        is_shown
        or any(_names(text, word) for word in words.values())
        or any(is_quoted(text, text, item) for item in quoted)
    )
