"""Wrapping up and resuming a conversation (conversation-view.js, conversation-summary.js)."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.conversation import TranslatedTurn
from jl_teacher.llm.schemas.summary import ConversationSummary, TranslatedExpression, TranslatedSummary
from tests.e2e.conftest import answer_question
from tests.fakes import PARTNER_REPLY, conversation_summary, conversation_turn, phrase_correction

pytestmark = pytest.mark.e2e

INPUT = "#conversation-text"
SUMMARY = ".conversation-summary"
SENTENCE = "友達と駅に会う。"


def _say(page: Page, text: str = SENTENCE) -> None:
    page.fill(INPUT, text)
    page.keyboard.press("Enter")


def _button(page: Page, name: str):
    return page.get_by_role("button", name=name)


@pytest.fixture
def talked(page: Page, app_url) -> Page:
    """A conversation with one answered message and text input."""
    page.goto(f"{app_url}/#/conversation")
    _button(page, "Type instead").click()
    _say(page)
    expect(page.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    return page


@pytest.fixture
def closed(talked: Page) -> Page:
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator(SUMMARY)).to_be_visible()
    return talked


def test_summary_replaces_the_input(talked: Page, llm):
    llm.responses[ConversationSummary] = lambda: conversation_summary(
        corrections=[
            phrase_correction(),
            phrase_correction(category="word", quote="友達", better="同僚"),
            phrase_correction(category="unnatural", quote="会う", better="会います"),
        ]
    )
    _button(talked, "Wrap Up Conversation").click()
    summary = talked.locator(SUMMARY)
    expect(summary.locator("h2")).to_be_focused()
    expect(summary.locator("h3")).to_have_text(["Mistakes", "Unnatural phrases", "Expressions to try"])
    mistakes = summary.locator("section").first.locator("> ul > li")
    expect(mistakes).to_contain_text(["Words友達 → 同僚", "Grammar駅に会う → 駅で会う"])
    expect(summary.locator("del")).to_have_text(["友達", "駅に会う"])
    expect(summary).to_contain_text("お会計をお願いします。")
    expect(talked.locator(INPUT)).to_be_hidden()
    expect(talked.locator("[data-state]")).to_have_count(0)
    expect(_button(talked, "Wrap Up Conversation")).to_have_count(0)
    talked.set_viewport_size({"width": 1000, "height": 400})
    talked.reload()
    expect(summary.locator("h2")).to_be_in_viewport()
    expect(talked.locator("#conversation-form")).to_be_hidden()


def test_empty_sections_are_left_out(talked: Page, llm):
    llm.responses[ConversationSummary] = lambda: conversation_summary(corrections=[], expressions=[])
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator(SUMMARY)).to_contain_text("No mistakes were found.")
    expect(talked.locator(f"{SUMMARY} h3")).to_have_count(0)


def test_conversation_is_resumed_and_wrapped_up_again(closed: Page, llm):
    _button(closed, "Resume Conversation").click()
    answer_question(closed, is_confirmed=False)
    expect(_button(closed, "Resume Conversation")).to_be_focused()
    closed.reload()
    expect(closed.locator(SUMMARY)).to_be_visible()
    _button(closed, "Resume Conversation").click()
    answer_question(closed)
    expect(closed.locator(SUMMARY)).to_have_count(0)
    expect(closed.locator(INPUT)).to_be_focused()
    _say(closed, "はい。")
    expect(closed.locator(".message .message-text")).to_have_count(4)
    _button(closed, "Wrap Up Conversation").click()
    expect(closed.locator(SUMMARY)).to_be_visible()
    assert llm.kinds().count("parse:ConversationSummary") == 2


def test_new_conversation_after_a_closed_one(closed: Page):
    closed.locator(".feature-item", has_text="Conversation Partner").click()
    start = closed.locator("[data-start=conversation]")
    expect(start.locator(INPUT)).to_be_visible()
    expect(_button(closed, "Wrap Up Conversation")).to_have_count(0)
    _say(closed)
    expect(closed.locator(".session-item")).to_have_count(2)
    expect(_button(closed, "Wrap Up Conversation")).to_be_visible()


def test_nothing_to_wrap_up(page: Page, app_url):
    page.goto(f"{app_url}/#/conversation")
    _button(page, "Type instead").click()
    _say(page, "Hello")
    expect(page.locator(".message.assistant")).to_be_visible()
    expect(_button(page, "Wrap Up Conversation")).to_have_count(0)


def test_unsent_text_is_kept(talked: Page, llm):
    talked.fill(INPUT, "まだ")
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator("#toast")).to_have_text("Send or delete your message first.")
    expect(talked.locator(INPUT)).to_have_value("まだ")
    assert "parse:ConversationSummary" not in llm.kinds()


def test_recording_is_finished_first(talked: Page, llm):
    _button(talked, "Speak instead").click()
    talked.locator("#conversation-form .voice-button").click()
    expect(_button(talked, "Stop recording")).to_be_visible()
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator("#toast")).to_have_text("Send or delete your message first.")
    expect(_button(talked, "Stop recording")).to_be_visible()
    assert "parse:ConversationSummary" not in llm.kinds()


def test_cancelled_and_failed_summary(talked: Page, llm, hold):
    release = hold()
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator("#conversation-end")).to_contain_text("Creating the summary...")
    expect(talked.locator("#conversation-form")).to_be_hidden()
    talked.locator("#conversation-end").get_by_role("button", name="Cancel").click()
    expect(talked.locator(INPUT)).to_be_visible()
    expect(talked.locator(INPUT)).to_have_value("")
    release.set()
    llm.fail.add("ConversationSummary")
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator("#toast")).to_contain_text("The Gemini API is currently unavailable.")
    expect(talked.locator(INPUT)).to_be_visible()
    expect(talked.locator(SUMMARY)).to_have_count(0)


def test_summary_continues_in_the_background(talked: Page, hold):
    release = hold()
    _button(talked, "Wrap Up Conversation").click()
    talked.locator("#new-session").click()
    expect(talked.locator(".session-item")).to_have_count(2)
    expect(talked.locator("#conversation-end .loading")).to_have_count(0)
    expect(_button(talked, "Wrap Up Conversation")).to_have_count(0)
    expect(talked.locator(INPUT)).to_be_visible()
    release.set()
    talked.locator(".session-item", has_text="ラーメン屋で食事する").click()
    expect(talked.locator(SUMMARY)).to_be_visible()


def test_conversation_that_was_closed_in_another_window(talked: Page, llm):
    other = talked.context.new_page()
    other.goto(talked.url)
    _button(other, "Wrap Up Conversation").click()
    expect(other.locator(SUMMARY)).to_be_visible()
    _say(talked, "はい。")
    expect(talked.locator("#toast")).to_have_text("This conversation was wrapped up. Resume it to continue.")
    expect(talked.locator(SUMMARY)).to_be_visible()
    _button(talked, "Resume Conversation").click()
    answer_question(talked)
    expect(talked.locator(INPUT)).to_have_value("はい。")


def test_conversation_that_was_continued_in_another_window(talked: Page, hold):
    release = hold()
    _button(talked, "Wrap Up Conversation").click()
    expect(talked.locator("#conversation-end")).to_contain_text("Creating the summary...")
    other = talked.context.new_page()
    other.goto(talked.url)
    _say(other, "はい。")
    expect(other.locator(".message .message-text")).to_have_count(4)
    release.set()
    expect(talked.locator("#toast")).to_have_text("The conversation was changed in the meantime.")
    expect(talked.locator(".message .message-text")).to_have_count(4)
    expect(talked.locator(SUMMARY)).to_have_count(0)


@pytest.mark.level("N5")
def test_translated_expressions(page: Page, app_url, llm):
    llm.responses[TranslatedTurn] = lambda: TranslatedTurn(
        **conversation_turn(reply="はい。").model_dump(), replies=[], how_to_say="", translation="Yes."
    )
    expression = {**conversation_summary().expressions[0].model_dump(), "phrase": "おちゃをください。"}
    llm.responses[TranslatedSummary] = lambda: TranslatedSummary(
        overview="You met a friend.",
        corrections=[],
        expressions=[TranslatedExpression(**{**expression, "usage": "To order."}, translation="Tea, please.")],
    )
    page.goto(f"{app_url}/#/conversation")
    _button(page, "Type instead").click()
    _say(page)
    _button(page, "Wrap Up Conversation").click()
    expect(page.locator(f"{SUMMARY} .help p")).to_have_text("Tea, please.")


def test_reject_a_correction_of_the_summary(closed: Page):
    summary = closed.locator(SUMMARY)
    expect(summary.locator("del")).to_have_count(1)
    _button(closed, "This correction is wrong").click()
    expect(summary.locator("del")).to_have_count(0)
    expect(summary).to_contain_text("Marked as wrong")
    expect(_button(closed, "Undo")).to_be_focused()
    _button(closed, "Undo").click()
    expect(summary.locator("del")).to_have_count(1)


def test_misheard_message_has_no_correction(closed: Page):
    summary = closed.locator(SUMMARY)
    expect(summary.locator("del")).to_have_count(1)
    _button(closed, "Recognized wrongly").click()
    expect(summary.locator("del")).to_have_count(0)
    expect(summary).to_contain_text("is not evaluated")
