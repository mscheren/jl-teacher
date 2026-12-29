"""Learning summary of a conversation: request to the model, checks of the answer, and closing the conversation."""

import json
import sqlite3
from collections import Counter
from collections.abc import Sequence
from typing import NamedTuple

from jl_teacher.catalogue import Text, UserError
from jl_teacher.kana import contains_japanese, is_only_japanese, spoken_form
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import OutputLanguage
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.summary import ConversationSummary, PhraseCorrection, UsefulExpression
from jl_teacher.repository import conversations, messages, sessions, summaries
from jl_teacher.repository.messages import Message, is_suggested, understood_lines, used_suggestions
from jl_teacher.repository.summaries import SummaryCorrection, SummaryExpression, SummaryResult
from jl_teacher.services.transcript import as_material

SUMMARY = Task(
    prompt="conversation/summary",
    function="conversation",
    schema=ConversationSummary,
    retry="conversation/summary_retry",
)
MAX_CHARACTERS = 20_000  # of the messages in a request
MAX_CORRECTIONS = 5  # per category
MAX_EXPRESSIONS = 3


class NothingToSummarizeError(UserError):
    """The learner has not said anything that was understood."""


class ConversationChangedError(UserError):
    """The conversation was continued, closed or deleted during the request."""


class _Transcript(NamedTuple):
    lines: list[Message]  # without what was not understood
    is_partial: bool


def _transcript(history: Sequence[Message]) -> _Transcript:
    """The understood messages, without the oldest ones if they are too long."""
    lines = understood_lines(history)
    start, length = len(lines), 0
    while start and length + len(lines[start - 1]["content"]) <= MAX_CHARACTERS:
        start -= 1
        length += len(lines[start]["content"])
    return _Transcript(lines[start:], start > 0)


def _is_said(phrase: str, said: Sequence[str]) -> bool:
    """True if one of the messages, in the form of `spoken_form`, contains the phrase."""
    spoken = spoken_form(phrase)
    return bool(spoken) and any(spoken in message for message in said)


def _problem(correction: PhraseCorrection, said: Sequence[str], language: OutputLanguage) -> str | None:
    if not _is_said(correction.quote, said):
        return f"the quote {correction.quote!r} is not part of a line of the learner."
    if not contains_japanese(correction.better):
        return f"better is missing for {correction.quote!r}."
    if not language.accepts(correction.explanation):
        return f"the explanation for {correction.quote!r} must be written in {language.name}."
    return None


def _corrections(checked: Sequence[PhraseCorrection]) -> list[SummaryCorrection]:
    """Every correction once, not too many of one category."""
    chosen: dict[tuple[str, str], SummaryCorrection] = {}
    counts: Counter[str] = Counter()
    for item in checked:
        key = spoken_form(item.quote), spoken_form(item.better)
        if key in chosen or counts[item.category] == MAX_CORRECTIONS:
            continue
        counts[item.category] += 1
        chosen[key] = {
            "category": item.category,
            "quote": item.quote.strip(),
            "better": item.better.strip(),
            "explanation": item.explanation.strip(),
        }
    return list(chosen.values())


def _expressions(answer: Sequence[UsefulExpression], said: Sequence[str]) -> list[SummaryExpression]:
    """The expressions that fit the role of the learner, are new and completely in Japanese."""
    chosen: dict[str, SummaryExpression] = {}
    for item in answer:
        if item.said_by == "partner_role":
            continue
        if is_only_japanese(item.phrase) and is_only_japanese(item.usage) and not _is_said(item.phrase, said):
            chosen.setdefault(spoken_form(item.phrase), {"phrase": item.phrase.strip(), "usage": item.usage.strip()})
    return list(chosen.values())[:MAX_EXPRESSIONS]


def _is_own(phrase: str, line: Message) -> bool:
    """Whether a phrase of a line (both in the form of `spoken_form`) comes from the learner, not from a suggestion."""
    used = used_suggestions(line)
    if not any(phrase in sentence for sentence in used):
        return True
    rest = text = spoken_form(line["content"])
    for sentence in used:
        rest = rest.replace(sentence, "\n")
    is_changed = any(phrase in sentence and sentence not in text for sentence in used)
    return phrase in rest and not is_changed


def _is_only_suggested(phrase: str, transcript: _Transcript) -> bool:
    """True if the learner said the phrase, but always as a part of a suggestion."""
    spoken = spoken_form(phrase)
    said = [line for line in transcript.lines if line["role"] == "user" and spoken in spoken_form(line["content"])]
    return bool(said) and not any(_is_own(spoken, line) for line in said)


def _relevant(transcript: _Transcript, answer: ConversationSummary) -> list[PhraseCorrection]:
    """The corrections that change what is heard, without those of suggested phrases."""
    return [
        item
        for item in answer.corrections
        if not item.sounds_same
        and spoken_form(item.quote) != spoken_form(item.better)
        and not _is_only_suggested(item.quote, transcript)
    ]


def _has_errors(transcript: _Transcript, answer: ConversationSummary) -> bool:
    return any(item.category != "unnatural" for item in _relevant(transcript, answer))


def _material(transcript: _Transcript) -> list[dict[str, object]]:
    """The lines for the request. Suggested sentences are marked, because the model judges only the learner's own."""
    return [
        {**content, "suggested": True} if line["role"] == "user" and is_suggested(line) else {**content}
        for line, content in zip(transcript.lines, as_material(transcript.lines), strict=True)
    ]


def _review(transcript: _Transcript, language: OutputLanguage, answer: ConversationSummary) -> Review[SummaryResult]:
    """Check an answer against the conversation. Entries that are not usable are left out."""
    said = [spoken_form(line["content"]) for line in transcript.lines if line["role"] == "user"]
    relevant = _relevant(transcript, answer)
    unusable_score = min(len(relevant), 1)  # a second answer without corrections must not replace unusable ones
    if not language.accepts(answer.overview):
        return Review(None, f"the overview must be written in {language.name}.", unusable_score)
    problems = [_problem(item, said, language) for item in relevant]
    corrections = _corrections([item for item, problem in zip(relevant, problems, strict=True) if problem is None])
    problem = next(filter(None, problems), None)
    if problem and not corrections:
        return Review(None, problem, unusable_score)
    result: SummaryResult = {
        "overview": answer.overview.strip(),
        "corrections": corrections,
        "expressions": _expressions(answer.expressions, said),
        "is_partial": transcript.is_partial,
    }
    return Review(result, problem, len(corrections))


def resume(conn: sqlite3.Connection, session_id: int) -> None:
    """Open a closed conversation again, which deletes its summary. Nothing happens if it is open.

    Args:
        conn: The caller commits.
        session_id: The conversation.
    """
    if summaries.delete_summary(conn, session_id):
        sessions.touch_session(conn, session_id)


def wrap_up(conn: sqlite3.Connection, assistant: Assistant, session_id: int) -> None:
    """Close a conversation with a summary. Nothing happens if it is closed already.

    Args:
        conn: The caller commits.
        assistant: Sends the requests.
        session_id: The conversation.

    Raises:
        NothingToSummarizeError: If no message of the learner was understood.
        ConversationChangedError: If the conversation was changed during the request. Nothing is stored.
        LLMError: If the request to the model fails or gives no usable answer. Nothing is stored.
    """
    if summaries.get_summary(conn, session_id):
        return
    situation = conversations.get_situation(conn, session_id)
    history = messages.list_messages(conn, session_id)
    transcript = _transcript(history)
    if situation is None or not any(line["role"] == "user" for line in transcript.lines):
        raise NothingToSummarizeError(Text("conversation.nothing_to_summarize"))
    request = [user(json.dumps(_material(transcript), ensure_ascii=False))]
    values = {"situation": situation, "corrections": MAX_CORRECTIONS, "expressions": MAX_EXPRESSIONS}
    answer = assistant.ask(SUMMARY, request, **values)
    answers: list[ConversationSummary] = []

    def _collect(candidate: ConversationSummary) -> Review[SummaryResult]:
        answers.append(candidate)
        return _review(transcript, assistant.languages.explanation, candidate)

    result = assistant.checked(SUMMARY, request, answer, _collect, **values)
    if result is None:
        raise LLMError(Text("conversation.not_usable"))
    # also not in an answer or a correction that is not used
    result["is_flawless"] = not any(_has_errors(transcript, item) for item in answers)
    if not summaries.add_summary(conn, session_id, result, history[-1]["id"]):
        raise ConversationChangedError(Text("conversation.changed"))
    sessions.touch_session(conn, session_id)
