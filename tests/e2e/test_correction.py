"""Text Correction (correction-view.js, correction-text.js, popover.js): input, corrected text, questions."""

import re

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.correction import Correction, TranslatedCorrection
from jl_teacher.services.correction import NOT_JAPANESE
from tests.fakes import JAPANESE_ANSWER, LEARNER_TEXT, clean_correction, correction, not_japanese

pytestmark = pytest.mark.e2e

START = "#correction-start textarea"
AREA = "#correction-area textarea"


@pytest.fixture
def start(page: Page, app_url) -> Page:
    page.goto(f"{app_url}/#/correction")
    expect(page.locator(START)).to_be_focused()
    return page


@pytest.fixture
def corrected(start: Page) -> Page:
    """The app with LEARNER_TEXT corrected."""
    start.fill(START, LEARNER_TEXT)
    start.keyboard.press("Enter")
    expect(start.locator(".corrected-text")).to_be_visible()
    return start


def test_text_is_shown_with_inline_corrections(corrected: Page):
    text = corrected.locator(".corrected-text")
    expect(text).to_have_text("昨日学校に行かないでした行きませんでした。\n犬を持っています飼っています。")
    expect(text.locator("del")).to_have_text(["行かないでした"])
    expect(text.locator("ins")).to_have_text(["に", "行きませんでした"])
    expect(text.locator("del")).to_have_css("text-decoration-line", "line-through")
    suggestion = text.locator(".edit.suggestion")
    expect(suggestion.locator(".removed")).to_have_css("text-decoration-style", "dotted")
    expect(suggestion.locator(".added")).to_have_text("飼っています")
    for edit in text.locator(".edit").all():
        expect(edit).to_have_css("display", "inline")
    expect(corrected.locator(".summary")).to_have_text("助詞と動詞の形を直しました。")
    expect(corrected.locator("#session-title")).to_have_text("昨日学校行かないでした。 犬を持っています。")
    expect(corrected.locator(".session-item")).to_have_count(1)
    assert corrected.url.endswith("#/correction/1")


def test_hover_and_focus_explain_a_correction(corrected: Page):
    popover = corrected.locator("#popover")
    corrected.locator(".edit.error").nth(1).hover()
    expect(popover).to_contain_text("Mistake")
    expect(popover).to_contain_text("行かないでした → 行きませんでした")
    expect(popover).to_contain_text("過去の否定の形です。")
    corrected.locator(".edit.suggestion").hover()
    expect(popover).to_contain_text("Suggestion")
    expect(popover).to_contain_text("動物には「飼う」を使います。")
    corrected.mouse.move(0, 0)
    expect(popover).to_be_hidden()
    corrected.locator(".edit.error").first.focus()
    expect(popover).to_contain_text("学校 → 学校に")
    corrected.locator(".feature-item", has_text="Text Correction").click()
    expect(popover).to_be_hidden()


def test_text_without_errors(start: Page, llm):
    llm.responses[Correction] = lambda: clean_correction("はい、そうです。")
    start.fill(START, "はい、そうです。")
    start.get_by_role("button", name="Check").click()
    expect(start.locator(".summary")).to_have_text("No mistakes were found.")
    expect(start.locator(".edit")).to_have_count(0)


def test_text_with_suggestions_only(start: Page, llm):
    edits = [correction().edits[-1]]
    llm.responses[Correction] = lambda: clean_correction("犬を飼っています。").model_copy(
        update={"edits": edits, "summary": "「飼う」が自然です。"}
    )
    start.fill(START, "犬を持っています。")
    start.keyboard.press("Enter")
    expect(start.locator(".summary p")).to_have_text(["No mistakes were found.", "「飼う」が自然です。"])


def test_rejected_text_can_be_changed_and_sent_again(start: Page, llm):
    llm.responses[Correction] = not_japanese
    start.fill(START, "今天天气很好")
    start.keyboard.press("Enter")
    expect(start.get_by_role("alert").first).to_have_text(str(NOT_JAPANESE))
    expect(start.locator(AREA)).to_have_value("今天天气很好")
    expect(start.locator("#chat")).to_be_hidden()
    llm.responses[Correction] = correction
    start.fill(AREA, LEARNER_TEXT)
    start.keyboard.press("Enter")
    expect(start.locator(".corrected-text")).to_be_visible()
    expect(start.locator("#chat")).to_be_visible()
    expect(start.locator(".session-item")).to_have_count(1)


def test_shift_enter_writes_a_new_line_and_an_empty_text_is_not_sent(start: Page, llm):
    start.keyboard.press("Enter")
    expect(start.locator(START)).to_have_value("")
    start.keyboard.type("a")
    start.keyboard.press("Shift+Enter")
    start.keyboard.type("b")
    expect(start.locator(START)).to_have_value("a\nb")
    assert llm.calls == []


def test_question_and_answer(corrected: Page, llm):
    llm.stream_text = JAPANESE_ANSWER
    expect(corrected.locator("#chat-attach")).to_be_hidden()
    corrected.fill("#chat-input", "Why に?")
    corrected.keyboard.press("Enter")
    expect(corrected.locator(".message.assistant")).to_have_text(JAPANESE_ANSWER)
    corrected.reload()
    expect(corrected.locator(".message.user")).to_have_text("Why に?")
    expect(corrected.locator(".edit")).to_have_count(3)


def test_images_are_not_accepted(corrected: Page, dispatch_files):
    dispatch_files("#chat-input", "paste")
    expect(corrected.locator("#toast")).to_have_text("Images cannot be attached here.")
    dispatch_files("#chat", "drop")
    dispatch_files("body", "paste")
    expect(corrected.locator(".attachment")).to_have_count(0)
    expect(corrected.locator(".corrected-text")).to_be_visible()


def test_new_analysis_asks_for_a_text(corrected: Page):
    corrected.click("#new-session")
    expect(corrected.locator(AREA)).to_be_focused()
    expect(corrected.locator("#chat")).to_be_hidden()
    expect(corrected.locator(".session-item")).to_have_count(2)


def test_leaving_and_returning_during_a_check(start: Page, hold):
    release = hold()
    checked, opened = (start.locator(f".session-item[data-id='{session_id}']") for session_id in (1, 2))
    start.fill(START, LEARNER_TEXT)
    start.keyboard.press("Enter")
    expect(start.locator(".loading")).to_be_visible()
    start.click("#new-session")
    expect(start.locator(AREA)).to_have_value("")
    checked.click()
    expect(start.locator("#correction-area .loading")).to_be_visible()
    opened.click()
    expect(start.locator(AREA)).to_be_visible()
    release.set()
    expect(checked.locator(".name")).to_have_text(re.compile("^昨日学校"))
    expect(opened.locator(".name")).to_have_text("New analysis")
    expect(start.locator(AREA)).to_be_visible()  # the open analysis is not replaced
    checked.click()
    expect(start.locator(".corrected-text")).to_be_visible()


def test_functions_have_separate_lists(corrected: Page):
    corrected.locator(".feature-item", has_text="Kanji Renderer").click()
    expect(corrected.locator("#session-list")).to_have_text("No analyses yet.")
    expect(corrected.locator("#kanji-dropzone")).to_be_visible()
    corrected.locator(".feature-item", has_text="Text Correction").click()
    expect(corrected.locator(".session-item")).to_have_count(1)


@pytest.mark.level("N5")
def test_beginners_see_translation_and_explanations_at_once(start: Page, llm):
    edits = [edit.model_copy(update={"explanation": "Use another word here."}) for edit in correction().edits]
    llm.responses[TranslatedCorrection] = lambda: TranslatedCorrection(
        **{**correction().model_dump(), "edits": edits, "summary": "Well done."}, translation="I have a dog at home."
    )
    start.fill(START, LEARNER_TEXT)
    start.keyboard.press("Enter")
    expect(start.locator(".help p")).to_have_text("I have a dog at home.")
    expect(start.locator(".help p")).to_be_visible()
    expect(start.locator(".listed-corrections li").first).to_contain_text("学校 → 学校に")


def test_reject_a_correction_and_take_it_back(corrected: Page):
    edit, clean = corrected.locator(".corrected-text .edit").first, corrected.locator(".clean-text p")
    text = clean.inner_text()
    edit.click()
    expect(corrected.locator("#popover")).to_be_hidden()
    corrected.locator("#sheet").get_by_role("button", name="This correction is wrong").click()
    expect(corrected.locator("#sheet")).to_be_hidden()
    expect(edit).to_have_class("edit rejected")
    expect(edit).to_have_text("学校")
    expect(edit).to_be_focused()
    expect(clean).to_have_text(text.replace("学校に", "学校"))
    corrected.reload()
    edit.press("Enter")
    expect(corrected.locator("#sheet")).to_contain_text("Marked as wrong")
    corrected.locator("#sheet").get_by_role("button", name="Undo").click()
    expect(clean).to_have_text(text)
