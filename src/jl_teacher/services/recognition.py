"""Image recognition: request to the model, deterministic post-processing, and storing the session render."""

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from functools import partial

from jl_teacher.dictionary.client import KanjiDictionary
from jl_teacher.images import ImageData
from jl_teacher.kana import contains_kanji, is_hiragana_reading, is_kanji, is_katakana_reading, to_katakana
from jl_teacher.llm.assistant import Assistant, Review, Task
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.kanji import KanjiRecognition, TranslatedRecognition
from jl_teacher.repository import renders, sessions
from jl_teacher.repository.renders import KanjiDetails, RenderResult, Word
from jl_teacher.services.kanji_info import add_dictionary_data
from jl_teacher.services.level_check import usable_translation
from jl_teacher.services.titles import apply_title, text_title

logger = logging.getLogger(__name__)

RECOGNIZE = Task(prompt="kanji/recognize", function="recognition", schema=KanjiRecognition, retry="kanji/retry")
RECOGNIZE_AND_TRANSLATE = replace(RECOGNIZE, schema=TranslatedRecognition)


def _clean_list(values: list[str]) -> list[str]:
    """Strip, drop empty values and duplicates, keep order."""
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))


def _readings(values: list[str], valid: Callable[[str], bool], kind: str, char: str) -> list[str]:
    """Clean readings and drop malformed ones (e.g. a kun'yomi containing Kanji); dropped values are logged."""
    cleaned = _clean_list(values)
    kept = [value for value in cleaned if valid(value)]
    if len(kept) != len(cleaned):
        logger.warning("Dropped malformed %s readings of %s: %s", kind, char, [v for v in cleaned if v not in kept])
    return kept


def normalize(recognition: KanjiRecognition) -> RenderResult:
    """Turn the model answer into the render result. Never trusts `contains_japanese_kanji` alone.

    The result is "no_kanji" unless the model says so *and* the transcription contains at least one Kanji.
    Segment readings and on'yomi are forced to Katakana, malformed dictionary readings are dropped, and
    dictionary entries are kept only for Kanji that occur in the text. A result with Kanji is titled with its
    transcribed text, so the session name is specific to the image; the model's description is only used
    for images without Kanji.

    Args:
        recognition: The answer of the model.

    Returns:
        The result for the page.
    """
    title = " ".join(recognition.title.split())
    lines: list[list[Word]] = [
        [{"text": s.text.strip(), "reading": to_katakana(s.reading.strip())} for s in line.segments if s.text.strip()]
        for line in recognition.lines
    ]
    lines = [line for line in lines if line]
    text = "".join(segment["text"] for line in lines for segment in line)
    if not recognition.contains_japanese_kanji or not contains_kanji(text):
        return {"status": "no_kanji", "title": title}
    used = {char for char in text if is_kanji(char)}
    kanji: dict[str, KanjiDetails] = {}
    for info in recognition.kanji:
        char = info.character.strip()
        if char in used and char not in kanji:
            kanji[char] = {
                "meanings": _clean_list(info.meanings),
                "onyomi": _readings([to_katakana(r) for r in info.onyomi], is_katakana_reading, "on'yomi", char),
                "kunyomi": _readings(info.kunyomi, is_hiragana_reading, "kun'yomi", char),
                "nanori": _readings(info.nanori, is_hiragana_reading, "nanori", char),
            }
    missing = used - kanji.keys()
    if missing:
        logger.warning("Model returned no dictionary entry for %d Kanji: %s", len(missing), "".join(sorted(missing)))
    return {"status": "kanji", "title": text_title(lines), "lines": lines, "kanji": kanji}


def _review(assistant: Assistant, answer: KanjiRecognition) -> Review[RenderResult]:
    """The result with the translation if the level needs one. Its absence is the only problem."""
    result, language = normalize(answer), assistant.languages.translation
    if language is None or result["status"] != "kanji":
        return Review(result)  # with the lowest score, so that it never replaces a transcribed text
    text = answer.translation if isinstance(answer, TranslatedRecognition) else ""
    if translation := usable_translation(assistant.languages, text):
        return Review({**result, "translation": translation}, score=2)
    return Review(result, f"translation must be written in {language.name}.", 1)


def recognize_image(assistant: Assistant, dictionary: KanjiDictionary, image: ImageData) -> RenderResult:
    """Recognize the text of an image.

    Args:
        assistant: Sends the requests to the model.
        dictionary: Replaces the readings and meanings of the model, if it has an entry.
        image: The validated image.

    Returns:
        The result for the page.

    Raises:
        LLMError: If the request to the model fails.
    """
    messages = [user([image])]
    task: Task[KanjiRecognition] = RECOGNIZE
    if assistant.languages.translation:
        task = RECOGNIZE_AND_TRANSLATE
    answer = assistant.ask(task, messages)
    recognized = assistant.checked(task, messages, answer, partial(_review, assistant)) or normalize(answer)
    result = add_dictionary_data(recognized, dictionary)
    logger.info("Recognized image %s: %s", image.sha256[:12], result["status"])
    return result


def set_session_render(
    conn: sqlite3.Connection, assistant: Assistant, dictionary: KanjiDictionary, session_id: int, image: ImageData
) -> bool:
    """Make `image` the single render of the session and infer the session name if it has none.

    Every session recognizes its own image; results are never shared between sessions. Uploading the image that
    is already the render of the session keeps the stored render (same result, no new request). The caller commits.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
        dictionary: Provides readings and meanings.
        session_id: The id of the session.
        image: The validated image.

    Returns:
        True if the image was recognized, False if the existing render was kept.

    Raises:
        LLMError: If the request to the model fails; the previous render stays untouched.
    """
    current = renders.get_render(conn, session_id)
    if current is not None and current["sha256"] == image.sha256:
        logger.info("Session %d: same image uploaded again, keeping the existing render", session_id)
        return False
    result = recognize_image(assistant, dictionary, image)
    image_id = renders.add_image(conn, session_id, image)
    renders.set_render(conn, session_id, image_id, result)
    apply_title(conn, session_id, result["title"])
    sessions.touch_session(conn, session_id)
    return True
