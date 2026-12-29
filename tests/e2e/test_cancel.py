"""Cancelling running requests (running.js, web/cancellation.py) and the message if the app does not answer."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import RENDERED
from tests.fakes import FIRST_PIECE, LEARNER_TEXT, PARTNER_REPLY, STREAMED_ANSWER

pytestmark = pytest.mark.e2e

QUESTION = "What does 駅 mean?"
ORDER = "注文お願いします。"


@pytest.fixture
def chat(page: Page, kanji_url) -> Page:
    """An open Kanji session without an image."""
    page.goto(kanji_url)
    page.click("#new-session")
    expect(page.locator(".session-item")).to_have_count(1)
    return page


def _ask(page: Page) -> None:
    page.fill("#chat-input", QUESTION)
    page.keyboard.press("Enter")


def _cancel(page: Page) -> None:
    page.get_by_role("button", name="Cancel").click()


def test_cancel_an_answer(chat: Page, hold, llm):
    release = hold()
    _ask(chat)
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    _cancel(chat)
    expect(chat.locator(".message")).to_have_text([QUESTION, "The answer was cancelled."])
    expect(chat.locator("#chat-input")).to_be_focused()
    expect(chat.locator("#chat-input")).to_have_value("")
    expect(chat.locator("#chat-cancel")).to_be_hidden()
    release.set()
    _ask(chat)
    expect(chat.locator(".message").last).to_have_text(STREAMED_ANSWER)
    chat.reload()
    expect(chat.locator(".message")).to_have_text([QUESTION, QUESTION, STREAMED_ANSWER])


def test_cancel_a_question_before_it_is_stored(chat: Page, dispatch_files):
    chat.route("**/messages", lambda route: None, times=1)
    dispatch_files("#chat-input", "paste")
    _ask(chat)
    expect(chat.locator(".message.user")).to_have_text(QUESTION)
    _cancel(chat)
    expect(chat.locator(".message")).to_have_count(0)
    expect(chat.locator("#chat-input")).to_have_value(QUESTION)
    expect(chat.locator(".attachment")).to_have_count(1)
    expect(chat.locator("#toast")).to_be_hidden()


def test_complete_answer_is_not_cancelled(chat: Page, app_url, hold):
    answer, name = hold(), hold()
    _ask(chat)
    answer.set()
    expect(chat.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)
    while len(chat.request.get(f"{app_url}/api/sessions/1").json()["messages"]) < 2:
        chat.wait_for_timeout(20)  # until the answer is stored, then the session is being named
    _cancel(chat)
    expect(chat.locator("#toast")).to_have_text("The answer is already complete.")
    name.set()
    expect(chat.locator("#session-title")).to_have_text("Kanji questions")
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_cancel_the_recognition(page: Page, kanji_url, hold, dispatch_files):
    page.goto(kanji_url)
    release = hold()
    dispatch_files("#kanji-dropzone", "drop")
    expect(page.locator("#render-area .loading")).to_be_visible()
    _cancel(page)
    expect(page.locator("#render-area .dropzone")).to_be_visible()
    expect(page.locator("#toast")).to_be_hidden()
    release.set()
    page.reload()
    expect(page.locator("#render-area .dropzone")).to_be_visible()  # the result was not stored
    dispatch_files("#render-area", "drop")
    expect(page.locator(RENDERED)).to_be_visible()


def test_cancel_a_correction(page: Page, app_url, hold):
    page.goto(f"{app_url}/#/correction")
    release = hold()
    page.fill("#correction-start textarea", LEARNER_TEXT)
    page.keyboard.press("Enter")
    expect(page.locator("#correction-area .loading")).to_be_visible()
    _cancel(page)
    expect(page.locator("#correction-area textarea")).to_have_value(LEARNER_TEXT)
    expect(page.locator("#correction-area textarea")).to_be_focused()
    expect(page.locator("#correction-area").get_by_role("alert")).to_have_count(0)
    release.set()
    page.get_by_role("button", name="Check").click()
    expect(page.locator(".corrected-text")).to_be_visible()


@pytest.mark.parametrize("mode", ["text", "voice"])
def test_cancel_a_turn(page: Page, app_url, hold, mode):
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    release = hold()
    page.fill("#conversation-text", ORDER)
    page.keyboard.press("Enter")
    expect(page.locator(".typing")).to_be_visible()
    if mode == "voice":
        page.get_by_role("button", name="Speak instead").click()
        expect(page.locator("#conversation-form .voice-status")).to_have_text("Waiting for the answer...")
    _cancel(page)
    expect(page.locator(".message")).to_have_count(0)
    expect(page.locator("#conversation-text")).to_have_value(ORDER)
    expect(page.locator("#conversation-cancel")).to_be_hidden()
    expect(page.locator("#toast")).to_be_hidden()
    release.set()
    page.locator("#conversation-send").click()
    expect(page.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    expect(page.locator(".message")).to_have_count(2)


def test_app_that_does_not_answer(chat: Page):
    chat.route("**/api/**", lambda route: route.abort())
    _ask(chat)
    expect(chat.locator("#toast")).to_have_text("The app does not answer. Please start it again.")
    expect(chat.locator("#chat-input")).to_have_value(QUESTION)
