"""Speech API: spoken messages, voice samples and recognition of recordings. Audio is never stored."""

from flask import Blueprint, Response, jsonify, request

from jl_teacher.audio import AudioError, validate_recording
from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.repository import messages as message_repo
from jl_teacher.repository.sessions import Kind
from jl_teacher.speech.synthesis import AUDIO_MIME, VOICES, SpeechError
from jl_teacher.web.common import db, settings, synthesizer, transcriber
from jl_teacher.web.responses import json_error, reject, require_session, revalidated

bp = Blueprint("speech", __name__, url_prefix="/api")

SAMPLE_TEXT = "こんにちは。今日は何を話しましょうか。"
SWITCHED_OFF = Text("recording.switched_off")
NO_SPEECH = Text("recording.no_speech")


def _speech(text: str, voice: str) -> Response | tuple[Response, int]:
    if voice not in {known.id for known in VOICES}:
        reject(400, Text("voice.unknown"))
    rate = settings().profile.speaking_rate
    try:
        return revalidated(f"{voice}\n{rate}\n{text}", AUDIO_MIME, lambda: synthesizer().synthesize(text, voice, rate))
    except SpeechError as exc:
        return json_error(502, exc.text)


@bp.get("/voices/<voice>/sample")
def get_sample(voice: str) -> Response | tuple[Response, int]:
    """A sentence spoken by the voice.

    Args:
        voice: The id of the voice.

    Returns:
        The audio, or an error as JSON.
    """
    return _speech(SAMPLE_TEXT, voice)


@bp.get("/sessions/<int:session_id>/messages/<int:message_id>/speech")
def get_speech(session_id: int, message_id: int) -> Response | tuple[Response, int]:
    """A message of a conversation as audio. Query parameter: `voice`.

    Args:
        session_id: The id of the session.
        message_id: The id of the message.

    Returns:
        The audio, or an error as JSON.
    """
    require_session(session_id, Kind.CONVERSATION)
    message = message_repo.get_message(db(), session_id, message_id)
    if message is None:
        reject(404, Text("conversation.no_message"))
    return _speech(message["content"], request.args.get("voice", ""))


@bp.post("/transcriptions")
def post_transcription() -> Response | tuple[Response, int]:
    """Recognize speech. Form field: `audio` (recording).

    Returns:
        `{"text": str}`. Errors: status 400 for an invalid recording, 409 if speech to text is off, 422 if nothing was
        said and 502 if the service fails.
    """
    service = transcriber()
    if service is None:
        return json_error(409, SWITCHED_OFF)
    file = request.files.get("audio")
    if file is None:
        return json_error(400, Text("recording.missing"))
    limit = settings().max_recording_bytes
    try:
        text = service.transcribe(validate_recording(file.stream.read(limit + 1), limit))
    except AudioError as exc:
        return json_error(400, exc.text)
    except LLMError as exc:
        return json_error(502, exc.text)
    if not text:
        return json_error(422, NO_SPEECH)
    return jsonify({"text": text})
