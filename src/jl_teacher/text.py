"""Texts that users enter."""

import unicodedata


def clean_text(raw: str) -> str:
    """The text with composed characters (macOS writes が as か + ゛) and uniform line breaks."""
    return "\n".join(unicodedata.normalize("NFC", raw).strip().splitlines())
