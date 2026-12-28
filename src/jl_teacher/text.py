"""Texts that users enter."""

import unicodedata


def clean_text(raw: str) -> str:
    """Bring an entered text into a uniform form.

    Args:
        raw: The text as received.

    Returns:
        The text without whitespace at the ends, with composed characters (macOS writes が as か + ゛) and uniform line
        breaks.
    """
    return "\n".join(unicodedata.normalize("NFC", raw).strip().splitlines())
