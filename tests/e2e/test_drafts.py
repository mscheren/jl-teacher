"""Texts that were not sent (drafts.js) in all inputs."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import answer_question
from tests.fakes import LEARNER_TEXT

pytestmark = pytest.mark.e2e

TEXT = "駅で友達に会う。"
DRAFTS = "Object.keys(localStorage).filter((key) => key.includes('draft')).length"
CONVERSATION = "#conversation-text"
CHAT = "#chat-input"


def _return(page: Page, is_reload: bool) -> None:
    """Open another page and come back, or load the page again."""
    if is_reload:
        page.reload()
        return
    address = page.url.split("#")[1]
    page.get_by_role("link", name="Settings").click()
    expect(page.locator("#settings-area form")).to_be_visible()
    page.evaluate("(address) => { location.hash = address; }", address)


@pytest.fixture
def corrected(page: Page, app_url) -> Page:
    """An open session of the correction, which takes questions."""
    page.goto(f"{app_url}/#/correction")
    page.fill("#correction-start textarea", LEARNER_TEXT)
    page.keyboard.press("Enter")
    expect(page.locator(".corrected-text")).to_be_visible()
    return page


@pytest.mark.parametrize("is_reload", [False, True], ids=["other page", "reload"])
@pytest.mark.parametrize(
    ("address", "selector"),
    [
        ("correction", "#correction-start textarea"),
        ("dictionary", "#dictionary-start textarea"),
        ("conversation", CONVERSATION),
        ("focus", "#capture-bar textarea"),
    ],
)
def test_text_stays(page: Page, app_url, address, selector, is_reload):
    page.goto(f"{app_url}/#/{address}")
    if address == "conversation":
        page.get_by_role("button", name="Type instead").click()
    page.fill(selector, TEXT)
    _return(page, is_reload)
    expect(page.locator(selector)).to_be_visible()
    expect(page.locator(selector)).to_have_value(TEXT)
    page.fill(selector, "")
    assert page.evaluate(DRAFTS) == 0


@pytest.mark.parametrize("is_reload", [False, True], ids=["other page", "reload"])
def test_every_session_has_its_own_question(corrected: Page, is_reload):
    first = corrected.url
    corrected.fill(CHAT, "First")
    corrected.locator(".feature-item", has_text="Text Correction").click()
    corrected.fill("#correction-start textarea", LEARNER_TEXT)
    corrected.keyboard.press("Enter")
    expect(corrected.locator(".session-item")).to_have_count(2)
    expect(corrected.locator(".corrected-text")).to_be_visible()
    expect(corrected.locator(CHAT)).to_have_value("")
    corrected.fill(CHAT, "Second")
    _return(corrected, is_reload)
    expect(corrected.locator(CHAT)).to_have_value("Second")
    corrected.goto(first)
    expect(corrected.locator(CHAT)).to_have_value("First")


def test_sent_text_does_not_return(corrected: Page):
    assert corrected.evaluate(DRAFTS) == 0
    corrected.fill(CHAT, "Why?")
    assert corrected.evaluate(DRAFTS) == 1
    corrected.keyboard.press("Enter")
    expect(corrected.locator(".message")).to_have_count(2)
    expect(corrected.locator("#chat-cancel")).to_be_hidden()  # the answer is stored
    corrected.reload()
    expect(corrected.locator(".message")).to_have_count(2)
    expect(corrected.locator(CHAT)).to_have_value("")
    corrected.locator(".feature-item", has_text="Text Correction").click()
    expect(corrected.locator("#correction-start textarea")).to_have_value("")


def test_text_of_a_failed_request_survives_a_restart(page: Page, app_url, llm):
    llm.fail = {"Correction", "ConversationTurn"}
    page.goto(f"{app_url}/#/correction")
    page.fill("#correction-start textarea", TEXT)
    page.keyboard.press("Enter")
    expect(page.locator("#correction-area").get_by_role("alert")).to_be_visible()
    page.reload()
    expect(page.locator("#correction-area textarea")).to_have_value(TEXT)
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    page.fill(CONVERSATION, TEXT)
    page.keyboard.press("Enter")
    expect(page.locator("#toast")).to_be_visible()
    page.reload()
    expect(page.locator(CONVERSATION)).to_have_value(TEXT)


@pytest.mark.parametrize("is_reload", [False, True], ids=["failure in another session", "reload"])
@pytest.mark.parametrize(
    ("address", "selector"),
    [("correction", "#correction-area textarea"), ("conversation", CONVERSATION), ("chat", CHAT)],
)
def test_text_of_an_interrupted_request_survives_a_restart(corrected: Page, llm, hold, address, selector, is_reload):
    session = corrected.url
    release = hold()
    routes: list = []  # a question is stored before its answer, so it has to be interrupted earlier
    if address == "chat":
        corrected.route("**/messages", routes.append)
        corrected.fill(CHAT, TEXT)
    else:
        corrected.goto(f"{session.split('#')[0]}#/{address}")
        start = CONVERSATION if address == "conversation" else "#correction-start textarea"
        if address == "conversation":
            corrected.get_by_role("button", name="Type instead").click()
        corrected.fill(start, TEXT)
    corrected.keyboard.press("Enter")
    expect(corrected.get_by_role("button", name="Cancel").locator("visible=true")).to_be_visible()
    session = corrected.url
    if not is_reload:
        corrected.get_by_role("link", name="Settings").click()
        llm.fail = {"Correction", "ConversationTurn"}
        release.set()
        for route in routes:
            route.abort()
        expect(corrected.locator("#toast")).to_be_visible()
    corrected.goto("about:blank")
    release.set()
    corrected.goto(session)
    expect(corrected.locator(selector)).to_have_value(TEXT)


def test_recognized_text_survives_a_restart(page: Page, app_url, transcriber):
    page.goto(f"{app_url}/#/conversation")
    for _ in range(2):
        page.locator("#conversation-form .voice-button").click()
    expect(page.locator(CONVERSATION)).to_have_value(transcriber.text)
    page.reload()
    expect(page.locator(CONVERSATION)).to_be_visible()
    expect(page.locator(CONVERSATION)).to_have_value(transcriber.text)


def test_changed_impression(client, page: Page, app_url):
    session_id = client.post("/api/impressions", data={"text": TEXT}).get_json()["session"]["id"]
    page.goto(f"{app_url}/#/impression/{session_id}")
    note, text = page.locator("#impression-note"), page.locator("#impression-text")
    note.fill("station")
    text.fill("")
    page.reload()
    expect(note).to_have_value("station")
    expect(text).to_have_value("")
    expect(page.locator("#impression-saved")).to_have_text("Your last change is not saved yet.")
    text.fill(TEXT)
    page.get_by_role("button", name="Save").click()
    expect(page.locator("#impression-saved")).to_have_text("Saved.")
    assert page.evaluate(DRAFTS) == 0


def test_impression_that_is_saved_after_it_was_left(client, page: Page, app_url):
    session_id = client.post("/api/impressions", data={"text": TEXT}).get_json()["session"]["id"]
    page.goto(f"{app_url}/#/impression/{session_id}")
    page.fill("#impression-note", "station")
    routes: list = []
    page.route(f"**/api/sessions/{session_id}/impression", routes.append)
    with page.expect_request(f"**/api/sessions/{session_id}/impression"):
        page.get_by_role("button", name="Save").click()
    page.get_by_role("link", name="Settings").click()
    assert page.evaluate(DRAFTS) == 1
    with page.expect_response(f"**/api/sessions/{session_id}/impression"):
        routes[0].continue_()
    page.wait_for_function(f"{DRAFTS} === 0")


def test_deleted_session_leaves_nothing(corrected: Page):
    corrected.fill(CHAT, "First")
    corrected.locator(".session-item").hover()
    corrected.locator(".session-item").get_by_role("button", name="Delete").click()
    answer_question(corrected)
    expect(corrected.locator(".session-item")).to_have_count(0)
    assert corrected.evaluate(DRAFTS) == 0


def test_old_and_damaged_drafts_are_removed(page: Page, app_url):
    page.goto(app_url)
    page.evaluate("""() => {
      const day = 24 * 60 * 60 * 1000;
      const store = (key, days) => localStorage.setItem(
        `jl-teacher-draft-${key}-new`, JSON.stringify({ text: key, time: Date.now() - days * day }));
      store("correction", 29);
      store("dictionary", 31);
      localStorage.setItem("jl-teacher-draft-conversation-new", "{");
    }""")
    time = "JSON.parse(localStorage.getItem('jl-teacher-draft-correction-new')).time"
    stored = page.evaluate(time)
    page.reload()
    page.goto(f"{app_url}/#/correction")
    expect(page.locator("#correction-start textarea")).to_have_value("correction")
    assert page.evaluate(DRAFTS) == 1
    assert page.evaluate(time) == stored  # drafts that are only shown also get older


def test_blocked_storage(page: Page, app_url):
    page.add_init_script(
        """Object.defineProperty(window, "localStorage", { get() { throw new Error("blocked"); } });"""
    )
    page.goto(f"{app_url}/#/correction")
    page.fill("#correction-start textarea", LEARNER_TEXT)
    page.keyboard.press("Enter")
    expect(page.locator(".corrected-text")).to_be_visible()
