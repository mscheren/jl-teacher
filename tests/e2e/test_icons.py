"""Icon buttons (icons.js): every icon button shows an SVG icon, no text glyphs, and has an accessible name."""

import pytest
from playwright.sync_api import Page

from tests.e2e.conftest import KANJI_IMAGE

pytestmark = pytest.mark.e2e

ICON_BUTTONS = """() => [...document.querySelectorAll(".icon-button, .attachment button")].map((button) => ({
  name: button.getAttribute("aria-label"),
  text: button.textContent.trim(),
  icons: button.querySelectorAll("svg.icon").length,
}))"""


def test_icon_buttons_use_svg_icons(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    with page.expect_file_chooser() as chooser:
        page.click("#chat-attach")
    chooser.value.set_files(KANJI_IMAGE)  # adds the attachment with its remove button
    buttons = page.evaluate(ICON_BUTTONS)
    names = {button["name"] for button in buttons}
    assert {"Switch to dark mode", "Rename", "Attach images", "Remove image"} <= names
    assert any(name.startswith("Rename ") and name != "Rename" for name in names)  # sidebar buttons
    assert any(name.startswith("Delete ") for name in names)
    for button in buttons:
        assert button["text"] == "", button
        assert button["icons"] >= 1, button
