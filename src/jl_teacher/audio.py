"""Validation of recordings. Untrusted input: the type is taken from the file content, not the client."""

from dataclasses import dataclass

# Formats browsers record and Gemini accepts: (offset, magic bytes, MIME type)
SIGNATURES: tuple[tuple[int, bytes, str], ...] = (
    (0, b"\x1a\x45\xdf\xa3", "audio/webm"),
    (0, b"OggS", "audio/ogg"),
    (4, b"ftyp", "audio/mp4"),
)


class AudioError(ValueError):
    """Raised when an upload is not a supported recording or too large. The message is safe to show to users."""


@dataclass(frozen=True)
class Recording:
    """A validated recording."""

    data: bytes
    mime: str


def validate_recording(data: bytes, max_bytes: int) -> Recording:
    """Check size and format of uploaded bytes.

    Args:
        data: Raw file content.
        max_bytes: Upper size limit.

    Raises:
        AudioError: If the recording is empty, too large or not WebM, Ogg or MP4.
    """
    if not data:
        raise AudioError("The recording is empty.")
    if len(data) > max_bytes:
        raise AudioError(f"The recording is larger than {max_bytes // (1024 * 1024)} MB.")
    for offset, magic, mime in SIGNATURES:
        if data.startswith(magic, offset):
            return Recording(data=data, mime=mime)
    raise AudioError("The format of the recording is not supported.")
