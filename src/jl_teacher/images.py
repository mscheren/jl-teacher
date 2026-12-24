"""Validation of uploaded images. Untrusted input: the type is taken from the file content, not the client."""

import base64
import hashlib
from dataclasses import dataclass

# Formats Gemini accepts as image input and browsers can display
SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


class ImageError(ValueError):
    """Raised when an upload is not a supported image or too large. The message is safe to show to users."""


@dataclass(frozen=True)
class ImageData:
    """A validated image."""

    data: bytes
    mime: str

    @property
    def sha256(self) -> str:
        """Hex SHA-256 of the image bytes (detects a re-upload of the same image to a session)."""
        return hashlib.sha256(self.data).hexdigest()

    def data_url(self) -> str:
        """Return the image as a base64 data URL for the LLM request."""
        return f"data:{self.mime};base64,{base64.b64encode(self.data).decode('ascii')}"


def detect_mime(data: bytes) -> str | None:
    """Return the MIME type from the magic bytes, or None if the format is not supported."""
    for signature, mime in SIGNATURES:
        if data.startswith(signature):
            return mime
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_image(data: bytes, max_bytes: int) -> ImageData:
    """Check size and format of uploaded bytes.

    Args:
        data: Raw file content.
        max_bytes: Upper size limit.

    Raises:
        ImageError: If the file is empty, too large or not PNG, JPEG or WebP.
    """
    if not data:
        raise ImageError("The file is empty.")
    if len(data) > max_bytes:
        raise ImageError(f"The image is larger than {max_bytes // (1024 * 1024)} MB.")
    mime = detect_mime(data)
    if mime is None:
        raise ImageError("Unsupported file type. Please upload a PNG, JPEG or WebP image.")
    return ImageData(data=data, mime=mime)
