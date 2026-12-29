"""The single HTML page; everything else is loaded through the JSON API."""

from flask import Blueprint, current_app, render_template

from jl_teacher.llm.client import llm_endpoint
from jl_teacher.repository.sessions import MAX_NAME_LENGTH
from jl_teacher.services.impressions import MAX_TEXT_LENGTH
from jl_teacher.speech.synthesis import VOICES
from jl_teacher.web import chat, common, conversation, correction, impressions, lookup, responses

bp = Blueprint("pages", __name__)


@bp.get("/")
def index() -> str:
    """Render the app shell.

    Returns:
        The page as HTML.
    """
    limits = {  # read by static/js/limits.js, the lengths are in characters
        "attachments": current_app.config["MAX_ATTACHMENTS"],
        "description": lookup.MAX_QUERY_LENGTH,
        "impression": MAX_TEXT_LENGTH,
        "name": MAX_NAME_LENGTH,
        "note": impressions.MAX_NOTE_LENGTH,
        "question": chat.MAX_MESSAGE_LENGTH,
        "text": correction.MAX_TEXT_LENGTH,
        "turn": conversation.MAX_TURN_LENGTH,
    }
    settings = common.settings()
    return render_template(
        "index.html",
        needs_setup=llm_endpoint(settings).headers is None and responses.is_local_request(),
        has_voice_input=common.transcriber() is not None,
        voices=VOICES,
        limits=limits,
        level=settings.profile,
    )
