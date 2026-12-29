"""Limits of the server in the page (limits.js): texts that are too long are not sent and stay in the input."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.repository.sessions import MAX_NAME_LENGTH
from jl_teacher.web.chat import MAX_MESSAGE_LENGTH
from jl_teacher.web.conversation import MAX_TURN_LENGTH
from jl_teacher.web.correction import MAX_TEXT_LENGTH
from jl_teacher.web.lookup import MAX_QUERY_LENGTH
from tests.fakes import STREAMED_ANSWER, FakeTranscriber

pytestmark = pytest.mark.e2e

RARE_KANJI = "\U00020000"  # one character for Python, two for the length of a string in JavaScript


def _expect_error(page: Page, name: str, limit: int) -> None:
    message = f"The {name} must not be longer than {limit} characters. It has {limit + 1}."
    expect(page.locator("#toast")).to_have_text(message)


def test_text_for_correction(page: Page, app_url, llm):
    page.goto(f"{app_url}/#/correction")
    text = page.locator("#correction-start textarea")
    text.fill("あ" * (MAX_TEXT_LENGTH + 1))
    text.press("Enter")
    _expect_error(page, "text", MAX_TEXT_LENGTH)
    expect(text).to_have_value("あ" * (MAX_TEXT_LENGTH + 1))
    expect(page.locator(".session-item")).to_have_count(0)
    assert llm.calls == []
    text.fill(RARE_KANJI * MAX_TEXT_LENGTH + "\n")
    text.press("Enter")
    expect(page.locator(".session-item")).to_have_count(1)
    expect(page.locator("#correction-area .loading")).to_have_count(0)
    assert llm.calls


def test_description(page: Page, app_url, llm):
    page.goto(f"{app_url}/#/dictionary")
    text = page.locator("#dictionary-start textarea")
    text.fill("a" * (MAX_QUERY_LENGTH + 1))
    text.press("Enter")
    _expect_error(page, "text", MAX_QUERY_LENGTH)
    assert llm.calls == []
    text.fill("a" * MAX_QUERY_LENGTH)
    text.press("Enter")
    expect(page.locator(".entry")).to_have_count(2)


def test_question(page: Page, kanji_url, llm):
    page.goto(kanji_url)
    page.click("#new-session")
    question = page.locator("#chat-input")
    question.fill("x" * (MAX_MESSAGE_LENGTH + 1))
    question.press("Enter")
    _expect_error(page, "message", MAX_MESSAGE_LENGTH)
    expect(question).to_have_value("x" * (MAX_MESSAGE_LENGTH + 1))
    assert llm.calls == []
    question.fill("x" * MAX_MESSAGE_LENGTH)
    question.press("Enter")
    expect(page.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)


def test_turn(page: Page, app_url, llm):
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    text = page.locator("#conversation-text")
    text.fill("あ" * (MAX_TURN_LENGTH + 1))
    text.press("Enter")
    _expect_error(page, "message", MAX_TURN_LENGTH)
    expect(text).to_have_value("あ" * (MAX_TURN_LENGTH + 1))
    expect(page.locator(".session-item")).to_have_count(0)
    assert llm.calls == []


def test_spoken_turn_with_automatic_sending(page: Page, app_url, llm, transcriber: FakeTranscriber):
    transcriber.text = "あ" * (MAX_TURN_LENGTH + 1)
    page.goto(f"{app_url}/#/conversation")
    page.get_by_label("Send automatically").check()
    page.get_by_role("button", name="Speak", exact=True).click()
    page.get_by_role("button", name="Stop recording").click()
    _expect_error(page, "message", MAX_TURN_LENGTH)
    expect(page.locator("#conversation-text")).to_be_visible()
    expect(page.locator("#conversation-text")).to_have_value(transcriber.text)
    assert llm.calls == []


def test_attachments(page: Page, app, kanji_url, dispatch_files):
    app.config["MAX_ATTACHMENTS"] = 1
    page.goto(kanji_url)
    page.click("#new-session")
    expect(page.locator("#chat-input")).to_be_visible()
    dispatch_files("#chat-input", "paste")
    dispatch_files("#chat-input", "paste")
    expect(page.locator("#toast")).to_have_text("At most 1 images per message.")
    expect(page.locator(".attachment")).to_have_count(1)


def test_name(page: Page, kanji_url):
    page.goto(kanji_url)
    page.click("#new-session")
    page.click("#rename-session")
    expect(page.get_by_label("Name", exact=True)).to_have_attribute("maxlength", str(MAX_NAME_LENGTH))
