"""Speech API: spoken messages, voice samples and recognition of recordings. Audio is never stored."""

from flask import Blueprint, Response, abort, jsonify, request

from jl_teacher.audio import AudioError, validate_recording
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.sessions import Kind
from jl_teacher.speech.synthesis import AUDIO_MIME, VOICES, SpeechError
from jl_teacher.web.common import db, json_error, require_session, revalidated, settings, synthesizer, transcriber

bp = Blueprint("speech", __name__, url_prefix="/api")

SAMPLE_TEXT = "こんにちは。今日は何を話しましょうか。"
SWITCHED_OFF = "Voice input is switched off in the settings."
NO_SPEECH = "No speech was recognized. Please try again."


def _speech(text: str, voice: str) -> Response | tuple[Response, int]:
    if voice not in {known.id for known in VOICES}:
        abort(400, description="Unknown voice.")
    try:
        return revalidated(f"{voice}\n{text}", AUDIO_MIME, lambda: synthesizer().synthesize(text, voice))
    except SpeechError as exc:
        return json_error(502, str(exc))


@bp.get("/voices/<voice>/sample")
def get_sample(voice: str) -> Response | tuple[Response, int]:
    """A sentence spoken by the voice."""
    return _speech(SAMPLE_TEXT, voice)


@bp.get("/sessions/<int:session_id>/messages/<int:message_id>/speech")
def get_speech(session_id: int, message_id: int) -> Response | tuple[Response, int]:
    """A message of a conversation as audio. Query parameter: `voice`."""
    require_session(session_id, Kind.CONVERSATION)
    message = message_repo.get_message(db(), session_id, message_id)
    if message is None:
        abort(404, description="Message not found.")
    return _speech(message["content"], request.args.get("voice", ""))


@bp.post("/transcriptions")
def post_transcription() -> Response | tuple[Response, int]:
    """Recognize speech. Form field: `audio` (recording). Returns `{"text": str}`, 422 if nothing was said."""
    service = transcriber()
    if service is None:
        return json_error(409, SWITCHED_OFF)
    file = request.files.get("audio")
    if file is None:
        return json_error(400, "No recording was sent.")
    limit = settings().max_recording_bytes
    try:
        text = service.transcribe(validate_recording(file.stream.read(limit + 1), limit))
    except AudioError as exc:
        return json_error(400, str(exc))
    except LLMError as exc:
        return json_error(502, str(exc))
    if not text:
        return json_error(422, NO_SPEECH)
    return jsonify({"text": text})
