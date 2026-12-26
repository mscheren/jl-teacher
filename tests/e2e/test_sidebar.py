"""Session list (sidebar.js, main.js): create, rename, delete."""

import pytest
from playwright.sync_api import Dialog, Page, expect

from jl_teacher.repository.sessions import DEFAULT_NAMES, Kind

pytestmark = pytest.mark.e2e

DEFAULT_NAME = DEFAULT_NAMES[Kind.KANJI]


def test_new_session(page: Page, kanji_url):
    page.goto(kanji_url)
    expect(page.locator("#session-list")).to_have_text("No analyses yet.")
    page.click("#new-session")
    expect(page.locator("#session-title")).to_have_text(DEFAULT_NAME)
    expect(page.locator(".session-item.active .name")).to_have_text(DEFAULT_NAME)


def test_rename_in_header_and_sidebar(page: Page, kanji_url):
    page.goto(kanji_url)
    page.click("#new-session")
    page.click("#rename-session")
    page.get_by_role("textbox", name="Name").fill("Station signs")
    page.keyboard.press("Enter")
    expect(page.locator("#session-title")).to_have_text("Station signs")
    item = page.locator(".session-item")
    item.hover()
    item.get_by_role("button", name="Rename Station signs").click()
    page.get_by_role("textbox", name="Name").fill("Menus")
    page.keyboard.press("Enter")
    expect(item.locator(".name")).to_have_text("Menus")
    expect(page.locator("#session-title")).to_have_text("Menus")


def test_delete_after_confirmation(page: Page, kanji_url):
    page.goto(kanji_url)
    page.click("#new-session")
    messages = []

    def accept(dialog: Dialog) -> None:
        messages.append(dialog.message)
        dialog.accept()

    page.once("dialog", accept)
    item = page.locator(".session-item")
    item.hover()
    item.get_by_role("button", name=f"Delete {DEFAULT_NAME}").click()
    expect(item).to_have_count(0)
    expect(page.locator("[data-start=kanji]")).to_be_visible()
    assert messages == [f'Delete the analysis "{DEFAULT_NAME}" with its image and chat?']
