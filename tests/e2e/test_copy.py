"""Buttons that copy a text (copy.js)."""

import pytest
from playwright.sync_api import Locator, Page, expect

from jl_teacher.llm.schemas.correction import Correction
from tests.fakes import LEARNER_TEXT, clean_correction

pytestmark = pytest.mark.e2e

CLEAN_TEXT = "昨日学校に行きませんでした。\n犬を飼っています。"
WITHOUT_CLIPBOARD = """
  window.testClipboard = navigator.clipboard;
  Object.defineProperty(navigator, "clipboard", { value: undefined });
"""
REFUSED_CLIPBOARD = """
  window.testClipboard = navigator.clipboard;
  Object.defineProperty(navigator, "clipboard", { value: {
    writeText: () => Promise.reject(new DOMException("refused", "NotAllowedError")),
  } });
"""


@pytest.fixture
def opened(page: Page, app_url) -> Page:
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=app_url)
    page.goto(f"{app_url}/#/correction")
    return page


def _copied(page: Page, area: Locator) -> str:
    area.get_by_role("button", name="Copy").first.click()
    expect(area.get_by_role("button", name="Copied")).to_be_visible()
    text = page.evaluate("(window.testClipboard ?? navigator.clipboard).readText()")
    return text.replace("\r\n", "\n")


@pytest.mark.parametrize("script", ["", WITHOUT_CLIPBOARD, REFUSED_CLIPBOARD], ids=["present", "missing", "refused"])
def test_corrected_text(opened: Page, script):
    opened.add_init_script(script)
    opened.reload()
    opened.fill("#correction-start textarea", LEARNER_TEXT)
    opened.keyboard.press("Enter")
    expect(opened.locator(".clean-text p")).to_have_text(CLEAN_TEXT)
    assert _copied(opened, opened.locator(".clean-text")) == CLEAN_TEXT
    expect(opened.locator(".clean-text").get_by_role("button", name="Copy")).to_be_focused()  # confirmed for a moment


def test_flawless_text_is_not_repeated(opened: Page, llm):
    llm.responses[Correction] = lambda: clean_correction(CLEAN_TEXT)
    opened.fill("#correction-start textarea", CLEAN_TEXT)
    opened.keyboard.press("Enter")
    expect(opened.locator(".corrected-text")).to_be_visible()
    expect(opened.locator(".clean-text")).to_have_count(0)


def test_failure_is_shown(opened: Page):
    opened.add_init_script(REFUSED_CLIPBOARD + "document.execCommand = () => false;")
    opened.reload()
    opened.fill("#correction-start textarea", LEARNER_TEXT)
    opened.keyboard.press("Enter")
    opened.locator(".clean-text").get_by_role("button", name="Copy").click()
    expect(opened.locator("#toast")).to_be_visible()
    expect(opened.get_by_role("button", name="Copied")).to_have_count(0)


def test_answer_in_the_chat(opened: Page):
    opened.fill("#correction-start textarea", LEARNER_TEXT)
    opened.keyboard.press("Enter")
    opened.fill("#chat-input", "Why?")
    opened.keyboard.press("Enter")
    answer = opened.locator(".message.assistant")
    expect(answer.get_by_role("button", name="Copy")).to_be_visible()
    assert _copied(opened, answer) == answer.inner_text().strip()
    expect(opened.locator(".message.user").get_by_role("button")).to_have_count(0)


def test_messages_of_a_conversation(opened: Page, app_url):
    opened.goto(f"{app_url}/#/conversation")
    opened.get_by_role("button", name="Type instead").click()
    opened.fill("#conversation-text", "こんにちは")
    opened.keyboard.press("Enter")
    expect(opened.locator(".message.spoken")).to_have_count(2)
    for message in opened.locator(".message.spoken").all():
        assert _copied(opened, message) == message.locator(".message-text").inner_text()


def test_sentence_of_the_answer_assistant(opened: Page, app_url):
    opened.goto(f"{app_url}/#/conversation")
    opened.get_by_role("button", name="Answer Assistant").click()
    opened.locator("#sheet textarea").fill("I want to say hello")
    opened.keyboard.press("Enter")
    item = opened.locator("#sheet .suggestions li").first
    sentence = item.locator(".suggestion-sentence").inner_text()
    opened.evaluate("window.testClipboard = navigator.clipboard")
    opened.evaluate("Object.defineProperty(navigator, 'clipboard', { value: undefined })")
    assert _copied(opened, item) == sentence
    expect(opened.locator("#sheet")).to_be_visible()


def test_fallback_does_not_scroll_an_open_window(opened: Page, app_url):
    opened.add_init_script(WITHOUT_CLIPBOARD)
    opened.set_viewport_size({"width": 360, "height": 300})
    opened.goto(f"{app_url}/#/conversation")
    opened.reload()
    opened.get_by_role("button", name="Answer Assistant").click()
    sheet = opened.locator("#sheet")
    sheet.locator("textarea").fill("I want to say hello")
    opened.keyboard.press("Enter")
    button = sheet.locator(".suggestions").get_by_role("button", name="Copy").first
    button.scroll_into_view_if_needed()
    before = sheet.evaluate("node => node.scrollTop")
    assert sheet.evaluate("node => node.scrollHeight - node.clientHeight") > before
    button.evaluate("node => node.click()")
    expect(sheet.get_by_role("button", name="Copied")).to_be_visible()
    assert sheet.evaluate("node => node.scrollTop") == before


def test_entry_of_the_dictionary(opened: Page, app_url):
    opened.goto(f"{app_url}/#/dictionary")
    opened.fill("#dictionary-start textarea", "cat")
    opened.keyboard.press("Enter")
    entry = opened.locator(".entry").first
    lines = _copied(opened, entry).split("\n")
    assert lines[0].startswith(entry.locator("h2").inner_text())
    for definition in entry.locator(".definitions li").all_inner_texts():
        assert any(definition in line for line in lines)
