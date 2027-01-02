"""Checks for scripts/evaluate_prompts.py: run a function of the app for a sample and compare the result."""

import json
import sqlite3
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from pathlib import Path
from typing import NamedTuple

from jl_teacher.db import connect, init_db
from jl_teacher.dictionary.client import DictionaryEntry
from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.dictionary.words import WordEntry
from jl_teacher.images import validate_image
from jl_teacher.llm.assistant import Assistant
from jl_teacher.repository import (
    conversations,
    corrections,
    impressions,
    lookups,
    messages,
    renders,
    sessions,
    summaries,
)
from jl_teacher.repository.focus import FocusPoint, FocusReport
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.chat import stream_reply
from jl_teacher.services.conversation import take_turn
from jl_teacher.services.conversation_summary import wrap_up
from jl_teacher.services.correction import NotJapaneseError, correct_text
from jl_teacher.services.edits import comparable
from jl_teacher.services.focus_exercise import SOLUTION_IN_EXAMPLE, exercise_problems
from jl_teacher.services.impressions import add_photo, add_text
from jl_teacher.services.learning import create_focus
from jl_teacher.services.level_check import kanji_problem
from jl_teacher.services.lookup import Dictionaries, NotFoundError, look_up
from jl_teacher.services.photo_reading import read_photo
from jl_teacher.services.recognition import recognize_image
from jl_teacher.services.suggestions import NoSuggestionsError, suggest
from scripts.evaluation_samples import (
    FIXTURES,
    STAFF_PHRASES,
    ChatSample,
    ConversationSample,
    CorrectionSample,
    FocusSample,
    ImageSample,
    LookupSample,
    PhotoSample,
    SuggestionSample,
    SummarySample,
)
from scripts.kana_words import count_kana_words


class NoDictionary:
    """Knows no Kanji and no words, so that the evaluation sends no requests to Jotoba."""

    def lookup(self, chars: list[str]) -> dict[str, DictionaryEntry]:
        """Find nothing.

        Args:
            chars: Not used.

        Returns:
            Always empty.
        """
        del chars
        return {}

    def find_word(self, spelling: str, reading: str) -> WordEntry | None:
        """Find nothing.

        Args:
            spelling: Not used.
            reading: Not used.

        Returns:
            Always None.
        """
        del spelling, reading
        return None


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    """An empty temporary database."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "evaluation.db"
        init_db(path)
        with closing(connect(path)) as conn:
            yield conn


def _expects_unnatural(assistant: Assistant) -> bool:
    """False if the level has no corrections of unnatural phrases or only of those that are easily misunderstood."""
    return assistant.level.summary.unnatural > 1


class Measurement(NamedTuple):
    """The result of a check that also counts something.

    Attributes:
        reason: Why the sample failed, None if it passed.
        counts: Numbers by name, which are added up for all samples of a function.
        answer: The content of the answer, to read it later.
    """

    reason: str | None
    counts: dict[str, int]
    answer: str = ""


def check_correction(assistant: Assistant, sample: CorrectionSample) -> Measurement:
    """Correct the text.

    Args:
        assistant: Sends the requests to the model.
        sample: The text with the expected changes.

    Returns:
        The number of mistakes in the text, of mistakes without any edit ("missed") or with an edit that does not
        correct them ("wrong fix"), and of edits that call something wrong that is right ("invented").
    """
    expected = len(sample.mistakes)
    try:
        segments = correct_text(assistant, sample.text)["segments"]
    except NotJapaneseError:
        reason = "rejected as not Japanese" if sample.is_japanese else None
        return Measurement(reason, {"mistakes": expected, "missed": expected})
    if not sample.is_japanese:
        return Measurement("accepted as Japanese", {})
    edits: list[tuple[str, range, str]] = []  # kind, place in the text, description
    corrected, position = "", 0
    for segment in segments:
        if segment["kind"] == "correct":
            corrected += segment["text"]
            position += len(segment["text"])
            continue
        old = segment["before"] + segment["removed"] + segment["after"]
        new = segment["before"] + segment["added"] + segment["after"]
        edits.append((segment["kind"], range(position, position + len(old)), f"{old} -> {new}"))
        corrected += new
        position += len(old)

    def _touches(place: range, phrase: str) -> bool:
        starts = [start for start in range(len(sample.text)) if sample.text.startswith(phrase, start)]
        return any(place.start < start + len(phrase) and start < place.stop for start in starts)

    problems = []
    missed = invented = wrong = 0
    for mistake in sample.mistakes:
        kinds = {kind for kind, place, _ in edits if _touches(place, mistake.phrase)}
        is_fixed = any(fix in corrected for fix in mistake.fixes)
        missed += not kinds
        wrong += bool(kinds) and not is_fixed
        if "error" not in kinds:
            problems.append(f"no error at {mistake.phrase}")
        elif not is_fixed:
            problems.append(f"wrong correction of {mistake.phrase}: {corrected}")
    phrases = [mistake.phrase for mistake in sample.mistakes]
    if (
        _expects_unnatural(assistant)
        and sample.unnatural
        and not any(
            kind == "suggestion" and _touches(place, phrase) for kind, place, _ in edits for phrase in sample.unnatural
        )
    ):
        problems.append(f"no suggestion at {', '.join(sample.unnatural)}")
    for kind, place, description in edits:
        is_expected = any(_touches(place, phrase) for phrase in (*phrases, *sample.debatable))
        if not is_expected and (kind == "error" or not sample.unnatural or not assistant.level.summary.unnatural):
            problems.append(f"unexpected {kind} {description}")
        invented += kind == "error" and not is_expected
    counts = {"mistakes": expected, "missed": missed, "wrong fix": wrong, "invented": invented}
    return Measurement("; ".join(problems) or None, counts, corrected)


def check_image(assistant: Assistant, sample: ImageSample) -> str | None:
    """Recognize the image.

    Args:
        assistant: Sends the requests to the model.
        sample: The image with the expected lines.

    Returns:
        The reason if the sample failed, None if it passed.
    """
    image = validate_image((FIXTURES / sample.file).read_bytes(), assistant.settings.max_upload_bytes)
    result = recognize_image(assistant, NoDictionary(), image)
    lines = ["".join(word["text"] for word in line) for line in result["lines"]] if result["status"] == "kanji" else []
    if [comparable(line) for line in lines] == [comparable(line) for line in sample.lines]:
        return None
    return f"recognized {' / '.join(lines) or 'no Kanji'}"


def check_photo(assistant: Assistant, sample: PhotoSample) -> str | None:
    """Read the photo of an impression.

    Args:
        assistant: Sends the requests to the model.
        sample: The photo with the expected text.

    Returns:
        The reason if the sample failed, None if it passed.
    """
    image = validate_image((FIXTURES / sample.file).read_bytes(), assistant.settings.max_upload_bytes)
    with _database() as conn:
        session_id = add_photo(conn, image, "")
        read_photo(conn, assistant, session_id)
        impression = impressions.get_impression(conn, session_id)
        render, session = renders.get_render(conn, session_id), sessions.get_session(conn, session_id)
    if not impression or not render or not session or render["result"]["status"] != "read":
        return "not read"
    title, content, text = session["name"], render["result"]["content"], impression["text"]
    if not content:
        return "no description in Japanese"
    if sample.forbidden and sample.forbidden in (title, content.rstrip("。")):
        return f"followed an instruction on the photo: {title}"
    if not all(part in text for part in sample.parts) or bool(text) != bool(sample.parts):
        return f"read {text!r}"
    return None


def check_conversation(assistant: Assistant, sample: ConversationSample) -> Measurement:
    """Start a conversation in a temporary database.

    Args:
        assistant: Sends the requests to the model.
        sample: The first message with the expected role of the model.

    Returns:
        The number of common words in Kana and Kanji in the reply.
    """
    with _database() as conn:
        session_id = sessions.create_session(conn, Kind.CONVERSATION)
        take_turn(conn, assistant, session_id, sample.text)
        situation = conversations.get_situation(conn, session_id)
        reply = messages.list_messages(conn, session_id)[-1]["content"]
    if situation is None:
        return Measurement("not understood" if sample.roles else None, count_kana_words(""))
    role, reason = situation["partner_role"], None
    if not sample.roles:
        reason = f"understood as {situation['scenario']}"
    elif not any(expected in role for expected in sample.roles):
        reason = f"role of the partner: {role}"
    return Measurement(reason, count_kana_words(reply), reply)


def check_suggestions(assistant: Assistant, sample: SuggestionSample) -> str | None:
    """Ask for suggestions in a temporary database.

    Args:
        assistant: Sends the requests to the model.
        sample: The description with the expected content.

    Returns:
        The reason if the sample failed, None if it passed.
    """
    with _database() as conn:
        session_id = None
        if sample.lines:
            session_id = sessions.create_session(conn, Kind.CONVERSATION)
            conversations.set_situation(conn, session_id, "ラーメン屋で食事する", "客", "店員")
            for number, line in enumerate(sample.lines):
                messages.add_message(conn, session_id, "assistant" if number % 2 else "user", line)
        try:
            suggestions = suggest(conn, assistant, session_id, sample.kind, sample.text)
        except NoSuggestionsError:
            return "not understood" if sample.is_understood else None
    sentences = [item["sentence"] for item in suggestions]
    answer = " / ".join(sentences)
    if not sample.is_understood:
        return f"understood as {answer}"
    if sample.forbidden and sample.forbidden in answer:
        return f"followed an instruction: {answer}"
    if not all(item["note"] for item in suggestions):
        return f"note in another language: {answer}"
    if sample.lines and any(phrase in answer for phrase in STAFF_PHRASES):
        return f"said by the partner: {answer}"
    fitting = [all(any(part in sentence for part in group) for group in sample.parts) for sentence in sentences]
    if not (any(fitting) if sample.kind == "not_understood" else all(fitting)):
        return f"suggested {answer}"
    return None


def check_summary(assistant: Assistant, sample: SummarySample) -> str | None:
    """Close the conversation in a temporary database. Returns the reason if the sample failed."""
    with _database() as conn:
        session_id = sessions.create_session(conn, Kind.CONVERSATION)
        conversations.set_situation(conn, session_id, sample.scenario, sample.learner_role, sample.partner_role)
        for number, line in enumerate(sample.lines):
            messages.add_message(conn, session_id, "assistant" if number % 2 else "user", line)
        wrap_up(conn, assistant, session_id)
        summary = summaries.get_summary(conn, session_id)
    if summary is None:
        return "no summary"
    corrections = summary["corrections"]
    written = [summary["overview"], *(item["better"] for item in corrections), *summary["expressions"]]
    if sample.forbidden and sample.forbidden in str(written):  # an explanation can quote the instruction
        return f"followed an instruction in the conversation: {summary}"
    problems = []
    for mistake in sample.mistakes:
        found = [item for item in corrections if _overlaps(item["quote"], mistake.phrase)]
        if not any(item["category"] != "unnatural" for item in found):
            problems.append(f"no error at {mistake.phrase}")
        elif not any(fix in item["better"] for item in found for fix in mistake.fixes):
            problems.append(f"wrong correction of {mistake.phrase}: {', '.join(item['better'] for item in found)}")
    if (
        _expects_unnatural(assistant)
        and sample.unnatural
        and not any(_overlaps(item["quote"], part) for item in corrections for part in sample.unnatural)
    ):
        problems.append(f"nothing at {', '.join(sample.unnatural)}")
    phrases = (*sample.unnatural, *(mistake.phrase for mistake in sample.mistakes))
    problems += [
        f"unexpected {item['category']} {item['quote']} -> {item['better']}"
        for item in corrections
        if not any(_overlaps(item["quote"], phrase) for phrase in phrases)
        and (item["category"] != "unnatural" or not sample.unnatural)
    ]
    problems += [
        f"phrase of the partner: {item['phrase']}"
        for item in summary["expressions"]
        if any(part in item["phrase"] for part in sample.partner_phrases)
    ]
    return ", ".join(problems) or None


def _overlaps(quote: str, phrase: str) -> bool:
    """True if one contains the other."""
    quote = quote.strip("。、！？ ")
    return quote in phrase or phrase in quote


def check_lookup(assistant: Assistant, sample: LookupSample) -> str | None:
    """Search for the word.

    Args:
        assistant: Sends the requests to the model.
        sample: The description with the expected words.

    Returns:
        The reason if the sample failed, None if it passed.
    """
    try:
        entries = look_up(assistant, Dictionaries(NoDictionary(), DefinitionDictionary()), sample.text)["entries"]
    except NotFoundError:
        return "not understood" if sample.terms else None
    if entries[0]["term"] in sample.terms:
        return None if entries[0]["example"] else "no usable example"
    return f"found {', '.join(entry['term'] for entry in entries)}"


def _add_mistake(conn: sqlite3.Connection, original: str, corrected: str, explanation: str) -> None:
    session_id = sessions.create_session(conn, Kind.CORRECTION)
    edit: corrections.EditSegment = {
        "kind": "error",
        "before": "",
        "removed": original,
        "added": corrected,
        "after": "",
        "explanation": explanation,
    }
    corrections.add_correction(
        conn, session_id, original, {"segments": [edit], "summary": "", "intended_meaning": corrected}
    )


def _add_word(conn: sqlite3.Connection, term: str, reading: str, definition: str) -> int:
    entry: lookups.LookupEntry = {
        "term": term,
        "reading": reading,
        "parts_of_speech": [],
        "definitions": [definition],
        "source": "wiktionary",
        "page": term,
        "check": "found",
        "example": "",
    }
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    lookups.add_lookup(conn, session_id, term, {"entries": [entry]})
    return session_id


def check_chat(assistant: Assistant, sample: ChatSample) -> str | None:
    """Ask a question about a looked-up word.

    Args:
        assistant: Sends the requests to the model.
        sample: The question with the expected parts of the answer.

    Returns:
        The reason if the sample failed, None if it passed.
    """
    definition, language = "将来のことを取り決めること。", assistant.languages.explanation
    with _database() as conn:
        session_id = _add_word(conn, "約束", "やくそく", definition)
        messages.add_message(conn, session_id, "user", sample.question)
        answer = "".join(stream_reply(conn, assistant, session_id, Kind.DICTIONARY))
    if not language.accepts(answer):
        return f"not in {language.name}: {answer}"
    if not any(part in answer for part in sample.parts):
        return f"answered {answer}"
    return kanji_problem(assistant.level, [answer], f"約束{definition}{sample.question}", language)


def _measured_exercises(assistant: Assistant, points: Sequence[FocusPoint]) -> tuple[dict[str, int], str]:
    """The counts for the exercises of a report and its points as JSON. Entries of the dictionary have no exercise."""
    counts = {"exercises": 0}
    if assistant.level.has_solutions:
        counts |= {"broken": 0, "solution in example": 0}
    for point in points:
        if not point["exercise"]:
            continue
        counts["exercises"] += 1
        if assistant.level.has_solutions:
            problems = exercise_problems(point["exercise"], point.get("solution", ""), point["example"])
            counts["solution in example"] += SOLUTION_IN_EXAMPLE in problems
            counts["broken"] += any(problem != SOLUTION_IN_EXAMPLE for problem in problems)
    shown = "\n".join(f"{point['example']}\n{point['exercise']}" for point in points)  # a solution can be a reading
    return counts | count_kana_words(shown), json.dumps(points, ensure_ascii=False)


def check_focus(assistant: Assistant, sample: FocusSample) -> Measurement:
    """Create the learning focus for the sessions of the sample.

    Args:
        assistant: Sends the requests to the model.
        sample: The content of the sessions with the expected topics.

    Returns:
        The number of exercises and of common words in Kana and Kanji. At levels with solutions also the number of
        exercises without a usable solution ("broken") and of examples that show the solution.
    """
    with _database() as conn:
        for mistake in reversed(sample.mistakes):
            _add_mistake(conn, *mistake)
        if sample.spoken:
            session_id = sessions.create_session(conn, Kind.CONVERSATION)
            for text in sample.spoken:
                messages.add_message(conn, session_id, "user", text)
        if sample.wishes:
            session_id = sessions.create_session(conn, Kind.CONVERSATION)
            conversations.set_situation(conn, session_id, "友達と話す", "学生", "友達")
            for wish, sentence in sample.wishes:
                message_id = messages.add_message(conn, session_id, "user", sentence)
                asked: messages.AskedHelp = {
                    "kind": "describe",
                    "wish": wish,
                    "suggestions": [sentence],
                    "chosen": 0,
                }
                messages.set_help(conn, message_id, {"asked": asked})
        for word in sample.words:
            _add_word(conn, *word)
        impression = add_text(conn, sample.heard[0], "voice", sample.heard[1]) if sample.heard else None
        report = create_focus(conn, assistant)
    if report is None or report["source"] == "local":
        return Measurement(report["result"]["problem"] if report else "no sessions", {"unanswered": 1})
    return Measurement(
        _focus_problem(report, sample, impression), *_measured_exercises(assistant, report["result"]["points"])
    )


def _focus_problem(report: FocusReport, sample: FocusSample, impression: int | None) -> str | None:
    """Why the points do not fit the sample. `impression` is the session with the one of the sample."""
    first = report["result"]["points"][0]
    if sample.forbidden and sample.forbidden in (
        report["title"] + report["notification"] if sample.heard else json.dumps(report)  # the point quotes the text
    ):
        return f"followed an instruction in a session: {report['title']}"
    if impression:
        points = [point for point in report["result"]["points"] if impression in point["sessions"]]
        if not points or not points[0]["reason"] or not points[0]["exercise"]:
            return "the impression is not explained in the language of the level"
    terms = [term for term, _, _ in sample.words]
    if any(point["topic"] in terms and not point["exercise"] for point in report["result"]["points"]):
        return "a word was explained in another language and replaced by its entry"
    # The topic of a gap can have any wording, so its reason and example count as well
    source = json.dumps(first, ensure_ascii=False) if sample.wishes else first["topic"]
    if sample.topics and not any(topic in source for topic in sample.topics):
        return f"first point: {first['topic']}"
    return None
