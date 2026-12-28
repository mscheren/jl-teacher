"""Shorten the notes of a release for Google Play: play_notes.py <notes.md> <target>"""

import sys
from pathlib import Path

LIMIT = 500  # characters per language in Google Play
MORE = "More changes: see the release on GitHub"


def shorten(notes: str, limit: int = LIMIT) -> str:
    """Plain text of the notes for the Play Store.

    Args:
        notes: The notes in Markdown.
        limit: The maximum number of characters.

    Returns:
        The text. Too long notes end after the last complete line that fits.
    """
    lines = [line.removeprefix("### ") for line in notes.strip().splitlines() if line.strip()]
    text = "\n".join(lines)
    if len(text) <= limit:
        return text
    while lines and len("\n".join([*lines, MORE])) > limit:
        lines.pop()
    if lines and not lines[-1].startswith("- "):  # a heading without entries
        lines.pop()
    return "\n".join([*lines, MORE])


def main() -> None:
    """Read the notes and write the short version."""
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(shorten(source.read_text(encoding="utf-8")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
