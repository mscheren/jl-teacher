from scripts.play_notes import LIMIT, MORE, shorten


def test_short_notes_stay_complete():
    assert (
        shorten("\n### Features\n\n- One\n- Two\n\n### Fixes\n\n- Three\n") == "Features\n- One\n- Two\nFixes\n- Three"
    )


def test_long_notes_end_after_a_complete_line():
    text = shorten("### Features\n\n" + "\n".join(f"- Entry number {number}" for number in range(100)))
    lines = text.splitlines()
    assert len(text) <= LIMIT
    assert lines[-1] == MORE
    assert lines[-2] == f"- Entry number {len(lines) - 3}"


def test_no_heading_without_entries_at_the_end():
    notes = "### Features\n\n" + f"- {'a' * 430}\n\n### Fixes\n\n- {'b' * 100}"
    assert shorten(notes) == f"Features\n- {'a' * 430}\n{MORE}"
