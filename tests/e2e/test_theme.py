"""Light/dark theme (theme.js, app.css): system default, toggle, stored choice, Kanji colour."""

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

STORAGE_KEY = "jl-teacher-theme"


def theme(page: Page) -> str:
    return page.evaluate("document.documentElement.dataset.theme")


def stored(page: Page) -> str | None:
    return page.evaluate(f"localStorage.getItem('{STORAGE_KEY}')")


@pytest.mark.parametrize("system", ["light", "dark"])
def test_follows_the_system_setting(page: Page, app_url, system):
    page.emulate_media(color_scheme=system)
    page.goto(app_url)
    assert theme(page) == system
    assert stored(page) is None


def test_follows_a_system_change_while_open(page: Page, app_url):
    page.goto(app_url)
    page.emulate_media(color_scheme="dark")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")


def test_toggle_is_stored_and_switching_back_follows_the_system(page: Page, app_url):
    page.goto(app_url)
    toggle = page.locator("#theme-toggle")
    expect(toggle).to_have_attribute("aria-label", "Switch to dark mode")
    expect(toggle.locator(".icon-moon")).to_be_visible()
    toggle.click()
    assert (theme(page), stored(page)) == ("dark", "dark")
    expect(toggle).to_have_attribute("aria-label", "Switch to light mode")
    expect(toggle.locator(".icon-sun")).to_be_visible()
    page.reload()
    assert theme(page) == "dark"
    page.locator("#theme-toggle").click()
    assert (theme(page), stored(page)) == ("light", None)  # the system theme again: nothing stored


def test_kanji_are_white_on_dark_background(page: Page, kanji_url, upload):
    page.emulate_media(color_scheme="dark")
    page.goto(kanji_url)
    upload()
    expect(page.locator(".segment-text").first).to_have_css("color", "rgb(255, 255, 255)")
    expect(page.locator(".kanji-box")).not_to_have_css("background-color", "rgb(255, 255, 255)")
