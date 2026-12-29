"""Language of the interface (settings-page.js, texts.js)"""

import pytest
from playwright.sync_api import Page, expect

from tests.fakes import LEARNER_TEXT

pytestmark = pytest.mark.e2e

PAGES = {  # with a text that is only visible after the page was drawn
    "": "Eindruck hinzufügen",
    "#/kanji": "PNG, JPEG oder WebP",
    "#/correction": "Prüfen",
    "#/conversation": "Zum Sprechen klicken",
    "#/dictionary": "Suchen",
    "#/focus": "Noch kein Lernfokus.",
    "#/settings": "Zurücksetzen",
}


def _choose(page: Page, label: str, language: str, button: str) -> None:
    page.get_by_label(label).select_option(language)
    page.get_by_role("button", name=button, exact=True).click()


@pytest.fixture
def german(app, client) -> None:
    """The user has chosen German."""
    sections: dict[str, dict] = {"llm": {}, "speech": {}, "focus": {}, "reminders": {}}
    assert (
        client.put(
            "/api/settings", json={"language": "de", "level": "N2", "provider": "gemini", **sections}
        ).status_code
        == 200
    )


def test_change_the_language(page: Page, app_url):
    page.goto(f"{app_url}/#/settings")
    _choose(page, "Language of the app", "Deutsch", "Save")
    expect(page.get_by_role("button", name="Speichern")).to_be_visible()
    expect(page.locator("#settings-status")).to_have_text("Gespeichert.")
    expect(page).to_have_title("Einstellungen - JL Teacher")
    assert page.url.endswith("#/settings")
    _choose(page, "Sprache der App", "English", "Speichern")
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_visible()
    expect(page.locator("#settings-status")).to_be_empty()


def test_long_heading_fits_on_a_small_phone(german, page: Page, app_url):
    page.set_viewport_size({"width": 320, "height": 600})
    page.goto(f"{app_url}/#/conversation")
    heading = page.locator("[data-start=conversation] h1")
    expect(heading).to_be_visible()
    assert heading.evaluate("node => node.scrollWidth <= node.clientWidth")


def test_reset_returns_to_the_default_language(german, page: Page, app_url):
    page.goto(f"{app_url}/#/settings")
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Zurücksetzen").click()
    expect(page.locator("#settings-status")).to_have_text("The stored settings were removed.")


def test_text_that_was_not_sent_needs_a_confirmation(page: Page, app_url):
    page.goto(app_url)
    page.locator("#start-capture textarea").fill("駅")
    page.get_by_role("link", name="Settings").click()
    questions = []

    def accept(dialog):
        questions.append(dialog.message)
        dialog.accept()

    page.on("dialog", accept)
    _choose(page, "Language of the app", "Deutsch", "Save")
    expect(page.locator("html")).to_have_attribute("lang", "de")
    assert len(questions) == 1


def test_running_request_is_cancelled_after_a_confirmation(page: Page, app_url, client, hold):
    release = hold()
    page.goto(f"{app_url}/#/correction")
    page.get_by_label("Japanese text").fill(LEARNER_TEXT)
    page.get_by_role("button", name="Check").click()
    expect(page.locator("#correction-area")).to_contain_text("Checking text...")
    page.get_by_role("link", name="Settings").click()
    questions = []

    def refuse(dialog):
        questions.append(dialog.message)
        dialog.dismiss()

    page.once("dialog", refuse)
    _choose(page, "Language of the app", "Deutsch", "Save")
    assert "running requests" in questions[0]
    expect(page.locator("html")).to_have_attribute("lang", "en")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("html")).to_have_attribute("lang", "de")
    release.set()
    page.get_by_role("link", name="Textkorrektur").click()
    page.locator(".session-item").click()
    expect(page.get_by_label("Japanischer Text")).to_be_visible()
    [session] = client.get("/api/sessions?kind=correction").get_json()["sessions"]
    assert client.get(f"/api/sessions/{session['id']}").get_json()["correction"] is None


def test_german_session(german, page: Page, app_url):
    page.goto(f"{app_url}/#/correction")
    page.get_by_label("Japanischer Text").fill(LEARNER_TEXT)
    page.get_by_role("button", name="Prüfen").click()
    expect(page.locator(".corrected-text")).to_be_visible()
    expect(page.locator("#chat-input")).to_have_attribute(
        "placeholder", "Frage auf Englisch oder Japanisch (Enter zum Senden, Umschalt+Enter für eine neue Zeile)"
    )


@pytest.mark.parametrize("path", PAGES)
def test_german_pages_fit_on_a_phone(german, page: Page, app_url, path):
    page.set_viewport_size({"width": 360, "height": 740})
    page.goto(f"{app_url}/{path}")
    expect(page.get_by_text(PAGES[path], exact=True).locator("visible=true").first).to_be_visible()
    for details in page.locator("main details, .main details").all():
        details.evaluate("node => { node.open = true; }")
    widths = page.evaluate("""() => Array.from(document.querySelectorAll("body, body *"))
        .filter((node) => node.offsetParent && node.getBoundingClientRect().right > innerWidth + 1
            && !node.closest("aside, .sidebar, .visually-hidden"))
        .map((node) => `${node.tagName}.${node.className} ${node.getBoundingClientRect().right}`)""")
    assert widths == []
