"""Reading of the photos of impressions: text, title and a sentence about the content."""

import logging
import sqlite3
import threading

from jl_teacher.catalogue import Text
from jl_teacher.kana import contains_foreign_words, contains_japanese, is_only_japanese
from jl_teacher.llm.assistant import Assistant, Task
from jl_teacher.llm.errors import LLMError, QuotaError, UnusableAnswerError
from jl_teacher.llm.language import JAPANESE
from jl_teacher.llm.messages import user
from jl_teacher.llm.schemas.impression import PhotoReading
from jl_teacher.repository import impressions, renders, sessions
from jl_teacher.services.impressions import MAX_TEXT_LENGTH
from jl_teacher.services.titles import apply_title, shorten
from jl_teacher.text import clean_text

logger = logging.getLogger(__name__)

READ = Task(prompt="impression/photo", function="recognition", schema=PhotoReading)

READING_LOCK = threading.Lock()  # held until the commit, so that no photo is read twice at the same time
MAX_BEFORE_FOCUS = 2  # limits the time until a report is created
PLACEHOLDER = "写真"
UNUSABLE = Text("impression.not_described")


def _is_title(text: str) -> bool:
    return contains_japanese(text) and not contains_foreign_words(text)


def read_photo(conn: sqlite3.Connection, assistant: Assistant, session_id: int) -> bool:
    """Read the photo of an impression and name the session after it. The caller holds READING_LOCK and commits.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
        session_id: The id of the session.

    Returns:
        False if there is no unread photo, for example because it was read in the meantime.

    Raises:
        LLMError: If the request fails or the answer contains nothing usable. The photo stays unread.
    """
    render = renders.get_render(conn, session_id)
    if render is None or not impressions.is_unread(conn, session_id):
        return False
    image = renders.get_image(conn, session_id, render["image_id"])
    if image is None:  # deleted in the meantime
        return False
    answer = assistant.ask(READ, [user([image])])
    lines = [clean_text(line) for line in answer.lines if contains_japanese(line) or not contains_foreign_words(line)]
    text = "\n".join(filter(None, lines))[:MAX_TEXT_LENGTH]
    content = " ".join(answer.content.split())
    language = assistant.languages.explanation
    if not (is_only_japanese(content) if language == JAPANESE else language.accepts(content)):
        model = assistant.settings.models[READ.function].model
        logger.warning("The description of a photo is not in %s and left out (%s)", language.name, model)
        content = ""
    if not text and not content:
        raise UnusableAnswerError(UNUSABLE)
    title = next(filter(_is_title, (answer.title.strip(), *map(shorten, lines))), PLACEHOLDER)
    if not impressions.set_reading(conn, session_id, text, content):
        return False
    apply_title(conn, session_id, title)
    sessions.touch_session(conn, session_id)
    return True


def read_before_focus(conn: sqlite3.Connection, assistant: Assistant) -> None:
    """Read the newest unread photos, so that a new report can use them. Commits.

    Failures are logged. Nothing is read while another photo is being read, because the report must not wait for it.

    Args:
        conn: The database connection.
        assistant: Sends the requests to the model.
    """
    for session_id in impressions.unread_photos(conn, MAX_BEFORE_FOCUS):
        if not READING_LOCK.acquire(blocking=False):  # pylint: disable=consider-using-with  # it would wait
            return
        try:
            read_photo(conn, assistant, session_id)
            conn.commit()
        except LLMError as exc:
            logger.warning("The photo of session %d stays unread: %s", session_id, exc)
            if isinstance(exc, QuotaError):
                return
        finally:
            READING_LOCK.release()
