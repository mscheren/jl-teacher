"""The single HTML page; everything else is loaded through the JSON API."""

from flask import Blueprint, current_app, render_template

from jl_teacher.repository.sessions import MAX_NAME_LENGTH
from jl_teacher.speech.synthesis import VOICES
from jl_teacher.web import chat, common, conversation, correction

bp = Blueprint("pages", __name__)


@bp.get("/")
def index() -> str:
    """Render the app shell."""
    limits = {  # read by static/js/limits.js, the lengths are in characters
        "attachments": current_app.config["MAX_ATTACHMENTS"],
        "name": MAX_NAME_LENGTH,
        "question": chat.MAX_MESSAGE_LENGTH,
        "text": correction.MAX_TEXT_LENGTH,
        "turn": conversation.MAX_TURN_LENGTH,
    }
    return render_template("index.html", settings_url=common.settings().settings_url, voices=VOICES, limits=limits)
