"""Chat below the render (chat.js): empty state, streamed answer, image attachments."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import KANJI_IMAGE
from tests.fakes import STREAMED_ANSWER

pytestmark = pytest.mark.e2e


def test_no_empty_space_before_the_first_message(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    expect(page.locator("#chat-messages")).to_be_hidden()
    expect(page.locator("#chat-attachments")).to_be_hidden()


def test_question_and_answer(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    page.fill("#chat-input", "What does 駅 mean?")
    page.keyboard.press("Enter")
    expect(page.locator(".message.user")).to_have_text("What does 駅 mean?")
    expect(page.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)
    expect(page.locator("#chat-input")).to_have_value("")


def test_attach_and_remove_image(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    with page.expect_file_chooser() as chooser:
        page.click("#chat-attach")
    chooser.value.set_files(KANJI_IMAGE)
    attachment = page.locator(".attachment")
    expect(attachment).to_have_count(1)
    attachment.get_by_role("button", name="Remove image").click()
    expect(attachment).to_have_count(0)


def test_image_pasted_into_the_chat_is_an_attachment(page: Page, kanji_url, upload, dispatch_files, llm):
    page.goto(kanji_url)
    upload()
    dispatch_files("#chat-input", "paste")
    expect(page.locator(".attachment")).to_have_count(1)
    page.fill("#chat-input", "And this one?")
    page.keyboard.press("Enter")
    expect(page.locator(".message.user img")).to_have_count(1)
    expect(page.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)
    assert llm.kinds() == ["parse:KanjiRecognition", "stream"]  # the render was not replaced
