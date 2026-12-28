import base64
import hashlib

import pytest

from jl_teacher.images import ImageError, detect_mime, validate_image
from tests.fakes import JPEG, PNG

WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 16


@pytest.mark.parametrize(
    ("data", "mime"),
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp"), (WEBP[:12], "image/webp")],
)
def test_detect_mime_from_magic_bytes(data, mime):
    assert detect_mime(data) == mime


@pytest.mark.parametrize("data", [b"GIF89a....", b"<svg></svg>", b"RIFF\x00\x00\x00\x00WAVE", b"%PDF-1.7"])
def test_detect_mime_rejects_unsupported_formats(data):
    assert detect_mime(data) is None


def test_validate_image_returns_data_and_mime():
    image = validate_image(PNG, max_bytes=len(PNG))
    assert image.mime == "image/png"
    assert image.sha256 == hashlib.sha256(PNG).hexdigest()
    assert image.data_url() == "data:image/png;base64," + base64.b64encode(PNG).decode()


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"", "empty"), (PNG + b"x" * 100, "larger"), (b"plain text", "Unsupported")],
)
def test_validate_image_errors(data, message):
    with pytest.raises(ImageError, match=message):
        validate_image(data, max_bytes=50)
