import pytest

from jl_teacher.audio import AudioError, validate_recording
from tests.fakes import PNG, WEBM

OGG = b"OggS" + bytes(16)
MP4 = b"\x00\x00\x00\x1cftypiso5" + bytes(16)


@pytest.mark.parametrize(("data", "mime"), [(WEBM, "audio/webm"), (OGG, "audio/ogg"), (MP4, "audio/mp4")])
def test_format_is_taken_from_the_content(data, mime):
    recording = validate_recording(data, max_bytes=len(data))
    assert (recording.data, recording.mime) == (data, mime)


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"", "empty"), (WEBM + bytes(100), "larger"), (PNG, "not supported"), (b"text", "not supported")],
)
def test_invalid_recordings(data, message):
    with pytest.raises(AudioError, match=message):
        validate_recording(data, max_bytes=60)
