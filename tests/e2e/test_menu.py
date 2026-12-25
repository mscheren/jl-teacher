"""Functions of the app (features.js, menu.js, router.js, main.js): start page, menu and addresses."""

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

FUNCTIONS = ["Kanji Renderer", "Text Correction", "Conversation Partner"]


def test_start_page_offers_the_functions(page: Page, app_url):
    page.goto(app_url)
    expect(page.locator(".feature-card h2")).to_have_text(FUNCTIONS)
    expect(page.locator(".feature-item")).to_have_text(FUNCTIONS)
    expect(page.locator(".feature-item.active")).to_have_count(0)
    expect(page.locator("#new-session")).to_be_hidden()
    expect(page.locator("#session-list")).to_be_hidden()
    expect(page).to_have_title("JL Teacher")


def test_card_opens_the_function(page: Page, app_url):
    page.goto(app_url)
    page.locator(".feature-card", has_text="Kanji Renderer").click()
    expect(page.locator("[data-start=kanji]")).to_be_visible()
    expect(page.locator("#start-page")).to_be_hidden()
    expect(page.locator(".feature-item[aria-current=page]")).to_have_text("Kanji Renderer")
    expect(page.locator("#new-session")).to_have_text("New analysis")
    expect(page).to_have_title("Kanji Renderer - JL Teacher")
    assert page.url.endswith("#/kanji")


def test_menu_leads_from_a_session_to_the_function_and_the_name_to_the_start_page(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    page.locator(".feature-item", has_text="Kanji Renderer").click()
    expect(page.locator("[data-start=kanji]")).to_be_visible()
    expect(page.locator("#session-view")).to_be_hidden()
    expect(page.locator(".session-item")).to_have_count(1)
    page.locator(".sidebar .brand").click()
    expect(page.locator("#start-page")).to_be_visible()


def test_address_of_a_session_opens_it(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    page.reload()
    expect(page.locator("#session-title")).to_have_text("日本語を勉強します。")
    expect(page.locator(".session-item.active")).to_have_count(1)
    page.go_back()
    expect(page.locator("[data-start=kanji]")).to_be_visible()


@pytest.mark.parametrize("address", ["#/other", "#/conversation", "#/conversation/1", "#/kanji/x"])
def test_unknown_address_leads_to_the_start_page(page: Page, app_url, address):
    page.goto(f"{app_url}/{address}")
    expect(page.locator("#start-page")).to_be_visible()
    assert page.evaluate("location.hash") == ""


def test_missing_session_leads_to_the_function(page: Page, app_url):
    page.goto(f"{app_url}/#/kanji/99")
    expect(page.locator("#toast")).to_have_text("Session not found.")
    expect(page.locator("[data-start=kanji]")).to_be_visible()
    assert page.evaluate("location.hash") == "#/kanji"


def test_session_of_another_function_is_not_opened(page: Page, app_url):
    page.request.post(f"{app_url}/api/sessions", data={"kind": "correction"})
    page.goto(f"{app_url}/#/kanji/1")
    expect(page.locator("#toast")).to_have_text("Session not found.")
    expect(page.locator("#session-view")).to_be_hidden()
