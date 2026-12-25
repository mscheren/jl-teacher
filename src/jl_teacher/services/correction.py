"""Text correction: Gemini call, checks of the answer, and storing the result."""

import logging
import sqlite3
import unicodedata
from typing import Any

from jl_teacher.config import Settings
from jl_teacher.kana import contains_japanese, is_japanese_text
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.prompts.correction import CORRECTION_RETRY, CORRECTION_SYSTEM
from jl_teacher.llm.schemas.correction import Correction
from jl_teacher.repository import corrections, sessions
from jl_teacher.services.edits import Fit, build_segments
from jl_teacher.services.titles import apply_title, shorten

logger = logging.getLogger(__name__)

NO_ERRORS = "間違いは見つかりませんでした。"
NOT_JAPANESE = "日本語の文章として認識できませんでした。もう一度入力してください。"
UNUSABLE = "The model returned no usable correction. Please try again."


class NotJapaneseError(ValueError):
    """The text cannot be interpreted as Japanese. The message is safe to show to users."""


def clean_text(raw: str) -> str:
    """The learner's text with composed characters (macOS writes が as か + ゛) and uniform line breaks."""
    return "\n".join(unicodedata.normalize("NFC", raw).strip().splitlines())


def _language_problem(edits: list[dict[str, Any]], summary: str) -> str | None:
    if not all(is_japanese_text(edit["explanation"]) for edit in edits):
        return "every edit needs an explanation in Japanese."
    if edits and not is_japanese_text(summary):
        return "the summary must be written in Japanese."
    return None


def _review(text: str, answer: Correction) -> tuple[dict[str, Any] | None, Fit, str | None]:
    """Check an answer against the text.

    Returns:
        The result to show (None if the answer is unusable), how reliable it is, and the problem to report to the model
        (None if there is none).
    """
    changes = [edit for edit in answer.edits if edit.original != edit.corrected]
    segments, fit = build_segments(text, changes, answer.corrected_text)
    if fit == Fit.NONE:
        return None, fit, "the edits cannot be found in the learner's text or do not contain all changes."
    edits = [segment for segment in segments if segment["kind"] != "correct"]
    summary = answer.summary.strip() if edits else ""
    problem = _language_problem(edits, summary)
    if problem:
        return None, Fit.NONE, problem
    has_errors = any(edit["kind"] == "error" for edit in edits)
    result = {
        "segments": segments,
        "summary": summary if has_errors else NO_ERRORS + summary,
        "intended_meaning": answer.intended_meaning.strip(),
    }
    if fit != Fit.EXACT:
        problem = (
            "applying the edits to the learner's text does not give corrected_text. An edit is superfluous or missing."
        )
    return result, fit, problem


def correct_text(llm: LLMClient, settings: Settings, text: str) -> dict[str, Any]:
    """Correct a text. An answer that is not consistent is requested once more, then the more reliable one is used.

    Args:
        text: The learner's text, see `clean_text`.

    Returns:
        `{"segments": [...], "summary": str, "intended_meaning": str}`, for the segments see `build_segments`.
        Without errors the summary starts with NO_ERRORS.

    Raises:
        NotJapaneseError: If the text is not Japanese.
        LLMError: If the Gemini call fails or both answers are unusable.
    """
    if not contains_japanese(text):
        raise NotJapaneseError(NOT_JAPANESE)
    model, effort = settings.model_correction, settings.reasoning_effort_correction
    messages = [{"role": "system", "content": CORRECTION_SYSTEM}, {"role": "user", "content": text}]
    answer = llm.parse(model, messages, Correction, effort)
    if not answer.is_japanese:
        raise NotJapaneseError(NOT_JAPANESE)
    result, fit, problem = _review(text, answer)
    if problem:
        logger.warning("Correction requested again (%s): %s", fit.name, problem)
        messages += [
            {"role": "assistant", "content": answer.model_dump_json()},
            {"role": "user", "content": CORRECTION_RETRY.format(problem=problem)},
        ]
        try:
            second, second_fit, _ = _review(text, llm.parse(model, messages, Correction, effort))
        except LLMError:
            if result is None:
                raise
        else:
            logger.info("Second correction: %s", second_fit.name)
            result = second if second_fit >= fit else result
    if result is None:
        logger.error("Gemini returned no usable correction twice (model %s)", model)
        raise LLMError(UNUSABLE)
    return result


def set_session_correction(
    conn: sqlite3.Connection, llm: LLMClient, settings: Settings, session_id: int, text: str
) -> bool:
    """Correct `text`, store it as the text of the session and name the session after it. The caller commits.

    Returns:
        False if the session got another text in the meantime, which is kept.

    Raises:
        NotJapaneseError, LLMError: See `correct_text`. Nothing is stored.
    """
    result = correct_text(llm, settings, text)
    if not corrections.add_correction(conn, session_id, text, result):
        return False
    apply_title(conn, session_id, shorten(text))
    sessions.touch_session(conn, session_id)
    return True
