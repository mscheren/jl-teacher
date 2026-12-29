"""Choice of language and level at the first start (profile-dialog.js) and in the settings (settings-page.js)."""

from dataclasses import replace

import pytest
from playwright.sync_api import Page, expect

from jl_teacher import create_app
from tests.e2e.conftest import answer_question

pytestmark = pytest.mark.e2e

DIALOG = "#profile-dialog"


@pytest.fixture
def without_level(monkeypatch) -> None:
    """The app before the first start. To be requested before `app_url`."""

    def create(settings, *clients):
        return create_app(replace(settings, level=None), *clients)

    monkeypatch.setattr("tests.conftest.create_app", create)


@pytest.fixture
def asked(without_level, page: Page, app_url) -> Page:
    page.goto(app_url)
    expect(page.locator(DIALOG)).to_be_visible()
    return page


def test_choice_at_the_first_start(asked: Page, client):
    asked.get_by_role("button", name="Start").click()  # needs a level
    expect(asked.locator(DIALOG)).to_be_visible()
    asked.locator(DIALOG).get_by_text("N4").click()
    asked.get_by_role("button", name="Start").click()
    expect(asked.locator(DIALOG)).to_have_count(0)
    assert client.get("/api/settings").get_json()["level"] == {"used": "N4", "is_chosen": True}
    asked.reload()
    expect(asked.locator(DIALOG)).to_have_count(0)


def test_dialog_cannot_be_skipped(asked: Page):
    for _ in range(3):
        asked.keyboard.press("Escape")
    expect(asked.locator(DIALOG)).to_be_visible()


def test_back_leaves_the_app(asked: Page):
    asked.evaluate("location.hash = '#/settings'")
    assert asked.evaluate("window.jlTeacher.back()") is False


def test_failure_is_shown(asked: Page):
    asked.route("**/api/settings/profile", lambda route: route.fulfill(status=500, json={"error": "Disk full"}))
    asked.locator(DIALOG).get_by_text("N4").click()
    asked.get_by_role("button", name="Start").click()
    expect(asked.locator("#profile-error")).to_have_text("Disk full")
    asked.unroute("**/api/settings/profile")
    asked.get_by_role("button", name="Start").click()
    expect(asked.locator(DIALOG)).to_have_count(0)


def test_dialog_fits_on_a_phone(asked: Page):
    asked.set_viewport_size({"width": 320, "height": 560})
    assert asked.locator(DIALOG).evaluate("(node) => node.scrollWidth <= node.clientWidth")
    asked.get_by_role("button", name="Start").scroll_into_view_if_needed()
    expect(asked.get_by_role("button", name="Start")).to_be_in_viewport()


def test_language_changes_the_dialog(asked: Page):
    asked.locator(DIALOG).get_by_text("N4").click()
    asked.locator("#profile-language").select_option("de")
    expect(asked.locator(DIALOG).get_by_role("heading")).to_have_text("Willkommen bei JL Teacher")
    expect(asked.locator("#profile-language")).to_have_value("de")
    expect(asked.locator(f"{DIALOG} input[value=N4]")).to_be_checked()


def test_level_in_the_settings(page: Page, app_url, client):
    page.goto(f"{app_url}/#/settings")
    page.get_by_label("Learner level").select_option("N5")
    page.get_by_role("button", name="Save").click()
    expect(page.locator("body")).to_have_attribute("data-level", "N5")
    expect(page.locator("#settings-status")).to_have_text("Saved.")
    expect(page.get_by_label("Learner level")).to_have_value("N5")
    assert client.get("/api/settings").get_json()["level"]["used"] == "N5"


def test_reset_asks_again(asked: Page, app_url):
    asked.locator(DIALOG).get_by_text("N1").click()
    asked.get_by_role("button", name="Start").click()
    expect(asked.locator(DIALOG)).to_have_count(0)
    asked.goto(f"{app_url}/#/settings")
    asked.get_by_role("button", name="Reset").click()
    answer_question(asked)
    expect(asked.locator(DIALOG)).to_be_visible()
