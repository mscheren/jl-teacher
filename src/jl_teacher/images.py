"""Validation of uploaded images. Untrusted input: the type is taken from the file content, not the client."""

import base64
import hashlib
from dataclasses import dataclass

from jl_teacher.catalogue import InvalidValueError, Text

# Formats Gemini accepts as image input and browsers can display
SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


class ImageError(InvalidValueError):
    """Raised when an upload is not a supported image or too large."""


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
        """The image for a request to the model.

        Returns:
            The data URL in Base64.
        """
        return f"data:{self.mime};base64,{base64.b64encode(self.data).decode('ascii')}"


def detect_mime(data: bytes) -> str | None:
    """Recognize the format of an image by its first bytes.

    Args:
        data: The content of the file.

    Returns:
        The MIME type, None if the format is not supported.
    """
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

    Returns:
        The image with its MIME type.

    Raises:
        ImageError: If the file is empty, too large or not PNG, JPEG or WebP.
    """
    if not data:
        raise ImageError(Text("image.empty"))
    if len(data) > max_bytes:
        raise ImageError(Text("image.too_large", limit=max_bytes // (1024 * 1024)))
    mime = detect_mime(data)
    if mime is None:
        raise ImageError(Text("image.unsupported"))
    return ImageData(data=data, mime=mime)
