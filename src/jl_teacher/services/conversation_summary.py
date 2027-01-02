"""Learning summary of a conversation: request to the model, checks of the answer, and closing the conversation."""

import json
import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import NamedTuple

from jl_teacher.catalogue import Text, UserError
from jl_teacher.kana import contains_foreign_words, contains_japanese, is_only_japanese, spoken_form
from jl_teacher.levels import SummaryLimits
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import JAPANESE, LanguagePolicy, OutputLanguage
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.summary import (
    ConversationSummary,
    PhraseCorrection,
    TranslatedExpression,
    TranslatedSummary,
    UsefulExpression,
)
from jl_teacher.repository import conversations, messages, sessions, summaries
from jl_teacher.repository.messages import (
    LearnerTurn,
    Message,
    is_suggested,
    learner_turns,
    understood_lines,
    used_suggestions,
)
from jl_teacher.repository.summaries import SummaryCorrection, SummaryExpression, SummaryResult
from jl_teacher.services.level_check import kanji_problem, usable_translation
from jl_teacher.services.transcript import as_material

SUMMARY = Task(
    prompt="conversation/summary",
    function="conversation",
    schema=ConversationSummary,
    retry="conversation/summary_retry",
)
MAX_LEVEL_PROBLEMS = 2  # see _level_problems
MAX_CHARACTERS = 20_000  # of the messages in a request


class NothingToSummarizeError(UserError):
    """The learner has not said anything that was understood."""


class ConversationChangedError(UserError):
    """The conversation was continued, closed or deleted during the request."""


class _Transcript(NamedTuple):
    lines: list[Message]  # without what was not understood
    turns: list[LearnerTurn]  # of the learner in `lines`
    is_partial: bool


def _transcript(history: Sequence[Message]) -> _Transcript:
    """The messages that both sides understood, without the oldest ones if they are too long."""
    lines = [line for line in understood_lines(history) if not line["is_misheard"]]
    start, length = len(lines), 0
    while start and length + len(lines[start - 1]["content"]) <= MAX_CHARACTERS:
        start -= 1
        length += len(lines[start]["content"])
    lines = lines[start:]
    ids = {line["id"] for line in lines}
    turns = [turn for turn in learner_turns(history) if turn.message["id"] in ids]
    return _Transcript(lines, turns, start > 0)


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


def _corrections(checked: Sequence[PhraseCorrection], limits: SummaryLimits) -> list[SummaryCorrection]:
    """Every correction once, not more than the level allows."""
    chosen: dict[tuple[str, str], SummaryCorrection] = {}
    counts: Counter[str] = Counter()
    for item in checked:
        key = spoken_form(item.quote), spoken_form(item.better)
        limit = limits.unnatural if item.category == "unnatural" else limits.per_category
        if key in chosen or counts[item.category] == limit:
            continue
        counts[item.category] += 1
        chosen[key] = {
            "category": item.category,
            "quote": item.quote.strip(),
            "better": item.better.strip(),
            "explanation": item.explanation.strip(),
        }
    return list(chosen.values())[: limits.corrections]


def _is_usage(text: str, language: OutputLanguage) -> bool:
    return language.accepts(text) and (language != JAPANESE or not contains_foreign_words(text))


def _expressions(
    answer: Sequence[UsefulExpression], said: Sequence[str], languages: LanguagePolicy
) -> list[SummaryExpression]:
    """The expressions that fit the role of the learner, are new and in the right languages."""
    chosen: dict[str, SummaryExpression] = {}
    for item in answer:
        if item.said_by == "partner_role":
            continue
        if (
            is_only_japanese(item.phrase)
            and _is_usage(item.usage, languages.explanation)
            and not _is_said(item.phrase, said)
        ):
            entry: SummaryExpression = {"phrase": item.phrase.strip(), "usage": item.usage.strip()}
            translation = item.translation if isinstance(item, TranslatedExpression) else ""
            if translation := usable_translation(languages, translation):
                entry["translation"] = translation
            chosen.setdefault(spoken_form(item.phrase), entry)
    return list(chosen.values())


def _is_own(phrase: str, turn: LearnerTurn) -> bool:
    """Whether a phrase of a message, in the form of `spoken_form`, comes from the learner, not from a suggestion."""
    used = used_suggestions(turn)
    if not any(phrase in sentence for sentence in used):
        return True
    rest = text = spoken_form(turn.message["content"])
    for sentence in used:
        rest = rest.replace(sentence, "\n")
    is_changed = any(phrase in sentence and sentence not in text for sentence in used)
    return phrase in rest and not is_changed


def _is_only_suggested(phrase: str, transcript: _Transcript) -> bool:
    """True if the learner said the phrase, but always as a part of a suggestion."""
    spoken = spoken_form(phrase)
    said = [turn for turn in transcript.turns if spoken in spoken_form(turn.message["content"])]
    return bool(said) and not any(_is_own(spoken, turn) for turn in said)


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
    suggested = {turn.message["id"] for turn in transcript.turns if is_suggested(turn)}
    return [
        {**content, "suggested": True} if line["id"] in suggested else {**content}
        for line, content in zip(transcript.lines, as_material(transcript.lines), strict=True)
    ]


def _level_problems(assistant: Assistant, transcript: _Transcript, result: SummaryResult) -> list[str]:
    """What the learner cannot use. Quoted and corrected phrases are allowed, because they come from the learner."""
    problems = []
    if assistant.languages.translation and any("translation" not in item for item in result["expressions"]):
        problems.append(f"every expression needs a translation in {assistant.languages.translation.name}.")
    corrections, expressions = result["corrections"], result["expressions"]
    texts = [result["overview"], *(item["explanation"] for item in corrections)]
    texts += [text for item in expressions for text in (item["phrase"], item["usage"])]
    seen = [line["content"] for line in transcript.lines if line["role"] == "user"] + [
        item["better"] for item in corrections
    ]
    if problem := kanji_problem(assistant.level, texts, "".join(seen), assistant.languages.explanation):
        problems.append(problem)
    return problems


def _score(limits: SummaryLimits, corrections: int, expressions: int, problems: int) -> int:
    """One correction counts more than all expressions, one expression more than all problems with the level."""
    weight = MAX_LEVEL_PROBLEMS + 1
    return weight * (limits.expressions + 1) * corrections + weight * expressions - problems


def _review(assistant: Assistant, transcript: _Transcript, answer: ConversationSummary) -> Review[SummaryResult]:
    """Check an answer against the conversation. Entries that are not usable are left out."""
    said = [spoken_form(line["content"]) for line in transcript.lines if line["role"] == "user"]
    language, limits = assistant.languages.explanation, assistant.level.summary
    relevant = [item for item in _relevant(transcript, answer) if limits.unnatural or item.category != "unnatural"]
    # A second answer without corrections must not replace unusable ones
    unusable_score = _score(limits, min(len(relevant), 1), 0, MAX_LEVEL_PROBLEMS)
    if not language.accepts(answer.overview):
        return Review(None, f"the overview must be written in {language.name}.", unusable_score)
    problems = [_problem(item, said, language) for item in relevant]
    corrections = _corrections(
        [item for item, problem in zip(relevant, problems, strict=True) if problem is None], limits
    )
    problem = next(filter(None, problems), None)
    if problem and not corrections:
        return Review(None, problem, unusable_score)
    result: SummaryResult = {
        "overview": answer.overview.strip(),
        "corrections": corrections,
        "expressions": _expressions(answer.expressions, said, assistant.languages)[: limits.expressions],
        "is_partial": transcript.is_partial,
    }
    minor = _level_problems(assistant, transcript, result)
    score = _score(limits, len(corrections), len(result["expressions"]), len(minor))
    return Review(result, " ".join(filter(None, [problem, *minor])) or None, score)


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
    schema: type[ConversationSummary] = TranslatedSummary if assistant.languages.translation else ConversationSummary
    task = replace(SUMMARY, schema=schema)
    answer = assistant.ask(task, request, situation=situation)
    answers: list[ConversationSummary] = []

    def _collect(candidate: ConversationSummary) -> Review[SummaryResult]:
        answers.append(candidate)
        return _review(assistant, transcript, candidate)

    result = assistant.checked(task, request, answer, _collect, situation=situation)
    if result is None:
        raise LLMError(Text("conversation.not_usable"))
    # also not in an answer or a correction that is not used
    result["is_flawless"] = not any(_has_errors(transcript, item) for item in answers)
    if not summaries.add_summary(conn, session_id, result, history[-1]["id"]):
        raise ConversationChangedError(Text("conversation.changed"))
    sessions.touch_session(conn, session_id)
