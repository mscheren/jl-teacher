"""Text correction: request to the model, checks of the answer, and storing the result."""

import sqlite3
from functools import partial

from jl_teacher.catalogue import Japanese, Text, UserError
from jl_teacher.kana import contains_japanese
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import OutputLanguage
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.correction import Correction
from jl_teacher.repository import corrections, sessions
from jl_teacher.repository.corrections import CorrectionResult, EditSegment
from jl_teacher.services.edits import Fit, build_segments
from jl_teacher.services.titles import apply_title, shorten

CORRECT = Task(prompt="correction/correct", function="correction", schema=Correction, retry="correction/retry")
NO_ERRORS = "間違いは見つかりませんでした。"
NOT_JAPANESE = Japanese("日本語の文章として認識できませんでした。もう一度入力してください。")
UNUSABLE = Text("correction.not_usable")


class NotJapaneseError(UserError):
    """The text cannot be interpreted as Japanese."""


def _language_problem(edits: list[EditSegment], summary: str, language: OutputLanguage) -> str | None:
    if not all(language.accepts(edit["explanation"]) for edit in edits):
        return f"every edit needs an explanation in {language.name}."
    if edits and not language.accepts(summary):
        return f"the summary must be written in {language.name}."
    return None


def _review(text: str, language: OutputLanguage, answer: Correction) -> Review[CorrectionResult]:
    """Check an answer against the text."""
    changes = [edit for edit in answer.edits if edit.original != edit.corrected]
    segments, fit = build_segments(text, changes, answer.corrected_text)
    if fit == Fit.NONE:
        return Review(None, "the edits cannot be found in the learner's text or do not contain all changes.")
    edits = [segment for segment in segments if segment["kind"] != "correct"]
    summary = answer.summary.strip() if edits else ""
    problem = _language_problem(edits, summary, language)
    if problem:
        return Review(None, problem)
    has_errors = any(edit["kind"] == "error" for edit in edits)
    result: CorrectionResult = {
        "segments": segments,
        "summary": summary if has_errors else NO_ERRORS + summary,
        "intended_meaning": answer.intended_meaning.strip(),
    }
    if fit != Fit.EXACT:
        problem = (
            "applying the edits to the learner's text does not give corrected_text. An edit is superfluous or missing."
        )
    return Review(result, problem, fit)


def correct_text(assistant: Assistant, text: str) -> CorrectionResult:
    """Correct a text. An answer that is not consistent is requested once more, then the more reliable one is used.

    Args:
        assistant: Sends the requests.
        text: The learner's text, see `clean_text`.

    Returns:
        The result to show. Without errors the summary starts with NO_ERRORS.

    Raises:
        NotJapaneseError: If the text is not Japanese.
        LLMError: If the request to the model fails or both answers are unusable.
    """
    if not contains_japanese(text):
        raise NotJapaneseError(NOT_JAPANESE)
    messages = [user(text)]
    answer = assistant.ask(CORRECT, messages)
    if not answer.is_japanese:
        raise NotJapaneseError(NOT_JAPANESE)
    result = assistant.checked(CORRECT, messages, answer, partial(_review, text, assistant.languages.explanation))
    if result is None:
        raise LLMError(UNUSABLE)
    return result


def set_session_correction(conn: sqlite3.Connection, assistant: Assistant, session_id: int, text: str) -> bool:
    """Correct `text`, store it as the text of the session and name the session after it. The caller commits.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
        session_id: The id of the session.
        text: The text of the learner.

    Returns:
        False if the session got another text in the meantime, which is kept.

    Raises:
        NotJapaneseError, LLMError: See `correct_text`. Nothing is stored.
    """
    result = correct_text(assistant, text)
    if not corrections.add_correction(conn, session_id, text, result):
        return False
    apply_title(conn, session_id, shorten(text))
    sessions.touch_session(conn, session_id)
    return True
