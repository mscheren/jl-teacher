"""The button "Try again" at a question without an answer (chat.js)."""

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

from tests.fakes import FIRST_PIECE, JAPANESE_ANSWER, LEARNER_TEXT, STREAMED_ANSWER, UNAVAILABLE

pytestmark = pytest.mark.e2e

QUESTION = "What does 駅 mean?"
CHAT_CHANGED = "The chat has changed in the meantime. Please try again."


@pytest.fixture
def chat(page: Page, kanji_url) -> Page:
    """An open Kanji session without an image."""
    page.goto(kanji_url)
    page.click("#new-session")
    expect(page.locator(".session-item")).to_have_count(1)
    return page


@pytest.fixture
def failed(chat: Page, llm) -> Page:
    """A chat with a question that was not answered. The model works again."""
    llm.fail.add("stream")
    _ask(chat)
    expect(chat.locator(".message")).to_have_text([QUESTION, UNAVAILABLE])
    llm.fail.clear()
    return chat


def _ask(page: Page) -> None:
    page.fill("#chat-input", QUESTION)
    page.keyboard.press("Enter")


def _button(page: Page) -> Locator:
    return page.get_by_role("button", name="Try again")


def test_failed_question(failed: Page):
    failed.fill("#chat-input", "Next question")
    _button(failed).click()
    expect(failed.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    expect(_button(failed)).to_have_count(0)
    expect(failed.locator("#chat-input")).to_be_focused()
    expect(failed.locator("#chat-input")).to_have_value("Next question")
    expect(failed.locator("#session-title")).to_have_text("Kanji questions")
    failed.reload()
    expect(failed.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    expect(_button(failed)).to_have_count(0)


def test_question_with_an_image_after_a_reload(chat: Page, llm, dispatch_files):
    llm.fail.add("stream")
    dispatch_files("#chat-input", "paste")
    _ask(chat)
    expect(_button(chat)).to_be_visible()
    llm.fail.clear()
    chat.reload()
    expect(chat.locator(".message")).to_have_text([QUESTION])
    _button(chat).click()
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    expect(chat.locator(".message.user img")).to_have_count(1)
    assert [part["type"] for part in llm.calls[1][1][-1]["content"]] == ["text", "image_url"]


def test_cancelled_question(chat: Page, hold):
    release = hold()
    _ask(chat)
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    expect(_button(chat)).to_have_count(0)
    chat.get_by_role("button", name="Cancel").click()
    expect(chat.locator(".message")).to_have_text([QUESTION, "The answer was cancelled."])
    _button(chat).click()  # the first request is still waiting for the model
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    release.set()
    chat.reload()
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_repetition_is_cancelled_and_fails(failed: Page, llm, hold):
    hold()
    _button(failed).click()
    expect(failed.locator(".message")).to_have_text([QUESTION, FIRST_PIECE])
    failed.get_by_role("button", name="Cancel").click()
    expect(failed.locator(".message")).to_have_text([QUESTION, "The answer was cancelled."])
    llm.fail.add("stream")
    _button(failed).click()
    expect(failed.locator(".message")).to_have_text([QUESTION, UNAVAILABLE])
    expect(_button(failed)).to_be_visible()


def test_leaving_and_returning_during_the_repetition(failed: Page, hold):
    release = hold()
    _button(failed).click()
    expect(failed.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    failed.locator(".feature-item.active").click()
    expect(failed.locator("#session-view")).to_be_hidden()
    failed.locator(".session-item").click()
    expect(failed.locator(".message")).to_have_text([QUESTION, FIRST_PIECE])
    expect(_button(failed)).to_have_count(0)
    release.set()
    expect(failed.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_question_answered_in_another_window(failed: Page, llm, browser: Browser):
    other = browser.new_page()
    other.goto(failed.url)
    _button(other).click()
    expect(other.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    other.close()
    calls = len(llm.calls)
    _button(failed).click()
    expect(failed.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    expect(failed.locator("#session-title")).to_have_text("Kanji questions")
    expect(_button(failed)).to_have_count(0)
    assert len(llm.calls) == calls


def test_question_answered_while_the_repetition_is_sent(failed: Page, app_url):
    outdated = failed.request.get(f"{app_url}/api/sessions/1").json()
    failed.request.post(f"{app_url}/api/sessions/1/messages/1/answer").body()
    failed.route("**/api/sessions/1", lambda route: route.fulfill(json=outdated), times=1)
    _button(failed).click()
    expect(failed.locator(".message")).to_have_text([QUESTION, CHAT_CHANGED])
    _button(failed).click()
    expect(failed.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_no_button_for_a_question_that_was_not_stored(chat: Page):
    chat.route("**/messages", lambda route: route.fulfill(status=500, json={"error": "Internal error."}), times=1)
    _ask(chat)
    expect(chat.locator("#toast")).to_have_text("Internal error.")
    expect(chat.locator("#chat-input")).to_have_value(QUESTION)
    expect(_button(chat)).to_have_count(0)


def test_question_about_a_correction(page: Page, app_url, llm):
    page.goto(f"{app_url}/#/correction")
    page.fill("#correction-start textarea", LEARNER_TEXT)
    page.keyboard.press("Enter")
    expect(page.locator(".corrected-text")).to_be_visible()
    llm.fail.add("stream")
    _ask(page)
    expect(page.locator(".message")).to_have_text([QUESTION, UNAVAILABLE])
    llm.fail.clear()
    llm.stream_text = JAPANESE_ANSWER
    _button(page).click()
    expect(page.locator(".message")).to_have_text([QUESTION, JAPANESE_ANSWER])
