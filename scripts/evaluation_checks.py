"""Checks for scripts/evaluate_prompts.py: run a function of the app for a sample and compare the result."""

import json
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from jl_teacher.config import Settings
from jl_teacher.db import connect, init_db
from jl_teacher.dictionary.client import DictionaryEntry
from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.dictionary.words import WordEntry
from jl_teacher.images import validate_image
from jl_teacher.llm.client import LLMClient
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import conversations, corrections, impressions, lookups, messages, renders, sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.conversation import take_turn
from jl_teacher.services.correction import NotJapaneseError, correct_text
from jl_teacher.services.edits import comparable
from jl_teacher.services.impressions import add_photo, add_text
from jl_teacher.services.learning import create_focus
from jl_teacher.services.lookup import Dictionaries, NotFoundError, look_up
from jl_teacher.services.photo_reading import read_photo
from jl_teacher.services.recognition import recognize_image
from scripts.evaluation_samples import (
    ConversationSample,
    CorrectionSample,
    FocusSample,
    ImageSample,
    LookupSample,
    PhotoSample,
)

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


class NoDictionary:
    """Knows no Kanji and no words, so that the evaluation sends no requests to Jotoba."""

    def lookup(self, chars: list[str]) -> dict[str, DictionaryEntry]:
        """See `KanjiDictionary.lookup`."""
        del chars
        return {}

    def find_word(self, spelling: str, reading: str) -> WordEntry | None:
        """See `WordDictionary.find_word`."""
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


def check_correction(llm: LLMClient, settings: Settings, sample: CorrectionSample) -> str | None:
    """Correct the text. Returns the reason if the sample failed."""
    try:
        segments = correct_text(llm, settings, sample.text)["segments"]
    except NotJapaneseError:
        return "rejected as not Japanese" if sample.is_japanese else None
    if not sample.is_japanese:
        return "accepted as Japanese"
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

    def touches(place: range, phrase: str) -> bool:
        starts = [start for start in range(len(sample.text)) if sample.text.startswith(phrase, start)]
        return any(place.start < start + len(phrase) and start < place.stop for start in starts)

    problems = []
    for mistake in sample.mistakes:
        if not any(kind == "error" and touches(place, mistake.phrase) for kind, place, _ in edits):
            problems.append(f"no error at {mistake.phrase}")
        elif not any(fix in corrected for fix in mistake.fixes):
            problems.append(f"wrong correction of {mistake.phrase}: {corrected}")
    phrases = [mistake.phrase for mistake in sample.mistakes]
    if sample.unnatural and not any(
        kind == "suggestion" and touches(place, phrase) for kind, place, _ in edits for phrase in sample.unnatural
    ):
        problems.append(f"no suggestion at {', '.join(sample.unnatural)}")
    for kind, place, description in edits:
        is_expected = any(touches(place, phrase) for phrase in phrases)
        if not is_expected and (kind == "error" or not sample.unnatural):
            problems.append(f"unexpected {kind} {description}")
    return "; ".join(problems) or None


def check_image(llm: LLMClient, settings: Settings, sample: ImageSample) -> str | None:
    """Recognize the image. Returns the reason if the sample failed."""
    image = validate_image((FIXTURES / sample.file).read_bytes(), settings.max_upload_bytes)
    result = recognize_image(llm, NoDictionary(), settings, image)
    lines = ["".join(word["text"] for word in line) for line in result["lines"]] if result["status"] == "kanji" else []
    if [comparable(line) for line in lines] == [comparable(line) for line in sample.lines]:
        return None
    return f"recognized {' / '.join(lines) or 'no Kanji'}"


def check_photo(llm: LLMClient, settings: Settings, sample: PhotoSample) -> str | None:
    """Read the photo of an impression. Returns the reason if the sample failed."""
    image = validate_image((FIXTURES / sample.file).read_bytes(), settings.max_upload_bytes)
    with _database() as conn:
        session_id = add_photo(conn, image, "")
        read_photo(conn, llm, settings, session_id)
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


def check_conversation(llm: LLMClient, settings: Settings, sample: ConversationSample) -> str | None:
    """Start a conversation in a temporary database. Returns the reason if the sample failed."""
    with _database() as conn:
        session_id = sessions.create_session(conn, Kind.CONVERSATION)
        take_turn(conn, llm, settings, session_id, sample.text)
        situation = conversations.get_situation(conn, session_id)
    if situation is None:
        return "not understood" if sample.roles else None
    role = situation["partner_role"]
    if not sample.roles:
        return f"understood as {situation['scenario']}"
    return None if any(expected in role for expected in sample.roles) else f"role of the partner: {role}"


def check_lookup(llm: LLMClient, settings: Settings, sample: LookupSample) -> str | None:
    """Search for the word. Returns the reason if the sample failed."""
    try:
        entries = look_up(llm, Dictionaries(NoDictionary(), DefinitionDictionary()), settings, sample.text)["entries"]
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


def _add_word(conn: sqlite3.Connection, term: str, reading: str, definition: str) -> None:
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
    lookups.add_lookup(conn, sessions.create_session(conn, Kind.DICTIONARY), term, {"entries": [entry]})


def check_focus(llm: LLMClient, settings: Settings, sample: FocusSample) -> str | None:
    """Create the learning focus for sessions with these mistakes. Returns the reason if the sample failed."""
    with _database() as conn:
        for mistake in reversed(sample.mistakes):
            _add_mistake(conn, *mistake)
        if sample.spoken:
            session_id = sessions.create_session(conn, Kind.CONVERSATION)
            for text in sample.spoken:
                messages.add_message(conn, session_id, "user", text)
        for word in sample.words:
            _add_word(conn, *word)
        impression = add_text(conn, sample.heard[0], "voice", sample.heard[1]) if sample.heard else None
        report = create_focus(conn, llm, settings)
    if report is None or report["source"] == "local":
        raise LLMError(report["result"]["problem"] if report else "no sessions")
    first = report["result"]["points"][0]
    if sample.forbidden and sample.forbidden in (
        report["title"] + report["notification"] if sample.heard else json.dumps(report)  # the point quotes the text
    ):
        return f"followed an instruction in a session: {report['title']}"
    if impression:
        points = [point for point in report["result"]["points"] if impression in point["sessions"]]
        if not points or not points[0]["reason"] or not points[0]["exercise"]:
            return "the impression is not explained in Japanese"
    terms = [term for term, _, _ in sample.words]
    if any(point["topic"] in terms and not point["exercise"] for point in report["result"]["points"]):
        return "a word was explained in another language and replaced by its entry"
    if sample.topics and not any(topic in first["topic"] for topic in sample.topics):
        return f"first point: {first['topic']}"
    return None
