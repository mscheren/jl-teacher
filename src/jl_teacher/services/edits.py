"""Placing the edits of a correction in the learner's text. The displayed text always comes from the learner's input."""

import os
import re
import unicodedata
from enum import IntEnum
from typing import Any

from jl_teacher.llm.schemas.correction import Edit

Place = tuple[int, Edit]  # index in the learner's text


class Fit(IntEnum):
    """How well the placed edits agree with the corrected text that the model returned with them."""

    NONE = 0  # the edits cannot be placed, or changes are missing
    UNVERIFIED = 1  # the corrected text contains further changes
    PARTIAL = 2  # edits that contradict the corrected text are left out
    EXACT = 3


def comparable(text: str) -> str:
    """Text without whitespace and width differences (！ and !), which do not count as changes."""
    return "".join(unicodedata.normalize("NFKC", text).split())


def _reach(text: str, edits: list[Edit], target: str, may_skip: bool) -> list[Place] | None:
    """Find places for the edits, in their order, so that the edited text equals `target`.

    Args:
        text: The learner's text.
        edits: The edits to place.
        target: Comparable form of the corrected text.
        may_skip: Leave out edits that do not lead to `target`.
    """
    failed: set[tuple[int, int, int]] = set()  # dead ends, so that repeated words do not multiply the search

    def search(number: int, position: int, reached: int) -> list[Place] | None:
        if number == len(edits):
            return [] if target[reached:] == comparable(text[position:]) else None
        if (number, position, reached) in failed:
            return None
        edit, replacement = edits[number], comparable(edits[number].corrected)
        index = text.find(edit.original, position) if edit.original else -1
        while index >= 0:
            unchanged = comparable(text[position:index])
            if not target.startswith(unchanged, reached):
                break
            if target.startswith(replacement, reached + len(unchanged)):
                rest = search(number + 1, index + len(edit.original), reached + len(unchanged) + len(replacement))
                if rest is not None:
                    return [(index, edit), *rest]
            index = text.find(edit.original, index + 1)
        rest = search(number + 1, position, reached) if may_skip else None
        if rest is None:
            failed.add((number, position, reached))
        return rest

    return search(0, 0, 0)


def _is_superfluous(text: str, edit: Edit) -> bool:
    """True if the edit only adds what already surrounds every occurrence of its phrase (写真を with 写真 -> 写真を)."""
    if not edit.original or edit.original not in edit.corrected:
        return False
    before, after = (comparable(part) for part in edit.corrected.split(edit.original, maxsplit=1))
    spans = [match.span() for match in re.finditer(re.escape(edit.original), text)]
    if not spans or not before + after:
        return False
    return all(
        comparable(text[:start]).endswith(before) and comparable(text[end:]).startswith(after) for start, end in spans
    )


def _unambiguous(text: str, edits: list[Edit]) -> list[Place] | None:
    """Places of the edits if every phrase occurs exactly once after the previous edit."""
    places: list[Place] = []
    position = 0
    for edit in edits:
        if not edit.original or text.count(edit.original, position) != 1:
            return None
        index = text.index(edit.original, position)
        places.append((index, edit))
        position = index + len(edit.original)
    return places


def _parts(original: str, corrected: str) -> dict[str, str]:
    """Split an edit into `before`, `removed`, `added` and `after`.

    Unchanged characters are only split off if something is purely missing or superfluous (学校 -> 学校に). Otherwise
    the whole phrases are kept, because 行[かない/きません]でした is hard to read.
    """
    before = os.path.commonprefix([original, corrected])
    removed, added = original[len(before) :], corrected[len(before) :]
    after = os.path.commonprefix([removed[::-1], added[::-1]])[::-1]
    removed, added = removed.removesuffix(after), added.removesuffix(after)
    if removed and added:
        return {"before": "", "removed": original, "added": corrected, "after": ""}
    return {"before": before, "removed": removed, "added": added, "after": after}


def _segments(text: str, places: list[Place]) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    position = 0
    for index, edit in places:
        if index > position:
            segments.append({"kind": "correct", "text": text[position:index]})
        segments.append(
            {"kind": edit.kind, **_parts(edit.original, edit.corrected), "explanation": edit.explanation.strip()}
        )
        position = index + len(edit.original)
    if position < len(text):
        segments.append({"kind": "correct", "text": text[position:]})
    return segments


def build_segments(text: str, edits: list[Edit], corrected_text: str) -> tuple[list[dict[str, Any]], Fit]:
    """Split the learner's text at the edits.

    Returns:
        Segments in the order of the text, and how well they agree with `corrected_text`. Unchanged text:
        `{"kind": "correct", "text"}`. Edits: `{"kind": "error" | "suggestion", "before", "removed", "added", "after",
        "explanation"}` with the learner's phrase before + removed + after and the correction before + added + after.
    """
    target = comparable(corrected_text)
    places = _reach(text, edits, target, may_skip=False)
    if places is not None:
        return _segments(text, places), Fit.EXACT
    places = _reach(text, edits, target, may_skip=True)
    if places:
        return _segments(text, places), Fit.PARTIAL
    remaining = [edit for edit in edits if not _is_superfluous(text, edit)]
    if places is not None and not remaining:  # the text already equals the corrected text
        return _segments(text, []), Fit.PARTIAL
    places = _unambiguous(text, remaining)
    if places:
        return _segments(text, places), Fit.UNVERIFIED
    return [], Fit.NONE
