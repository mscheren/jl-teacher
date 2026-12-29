"""Render upload (kanji-view.js, upload.js, render.js) and the Kanji hover box (popover.js)."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.kanji import KanjiRecognition, TranslatedRecognition
from tests.e2e.conftest import KANJI_IMAGE, RENDERED, answer_question
from tests.fakes import kanji_recognition, no_kanji_recognition

pytestmark = pytest.mark.e2e


def test_upload_renders_kanji_with_katakana_readings(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    expect(page.locator(".segment-text")).to_have_text(["日本語", "を", "勉強", "します", "。"])
    expect(page.locator(".segment-reading")).to_have_text(["ニホンゴ", "ヲ", "ベンキョウ", "シマス", ""])
    # the session is named after the transcribed text and listed in the sidebar
    expect(page.locator("#session-title")).to_have_text("日本語を勉強します。")
    expect(page.locator(".session-item .name")).to_have_text(["日本語を勉強します。"])
    assert page.url.endswith("#/kanji/1")


@pytest.mark.level("N5")
def test_help_for_beginners(page: Page, kanji_url, upload, llm):
    fields = kanji_recognition().model_dump()
    fields["lines"][0]["segments"].append({"text": "生ビール", "reading": "ナマビール"})
    answer = TranslatedRecognition(**fields, translation="I study Japanese.")
    llm.responses[TranslatedRecognition] = lambda: answer
    page.goto(kanji_url)
    upload()
    expect(page.locator(".segment-reading").first).to_have_text("にほんご")
    expect(page.locator(".segment-reading", has_text="ビール")).to_have_text("なまビール")
    expect(page.get_by_text("I study Japanese.")).to_be_visible()


@pytest.mark.level("N1")
def test_readings_after_a_click(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    reading = page.locator(".segment-reading").first
    expect(reading).to_be_hidden()
    page.get_by_role("button", name="Show readings").click()
    expect(reading).to_be_visible()
    page.get_by_role("button", name="Hide readings").click()
    expect(reading).to_be_hidden()


@pytest.mark.parametrize("kind", ["paste", "drop"])
def test_paste_and_drop_upload(page: Page, kanji_url, dispatch_files, kind):
    page.goto(kanji_url)
    expect(page.locator("#kanji-dropzone")).to_be_visible()
    dispatch_files("body" if kind == "paste" else "#kanji-dropzone", kind)
    page.wait_for_selector(RENDERED)
    expect(page.locator(".kanji").first).to_have_text("日")


def test_image_without_kanji(page: Page, kanji_url, upload, llm):
    llm.responses[KanjiRecognition] = no_kanji_recognition
    page.goto(kanji_url)
    upload()
    expect(page.locator(".no-kanji")).to_have_text("No Kanji found.")


def test_hover_box_shows_meanings_readings_and_source(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    upload()
    page.locator(".kanji", has_text="日").hover()
    popover = page.locator("#popover")
    expect(popover).to_be_visible()
    expect(popover).to_contain_text("day, sun")
    expect(popover).to_contain_text("ニチ、ジツ")
    expect(popover).to_contain_text("Source: Jotoba")
    page.mouse.move(0, 0)
    expect(popover).to_be_hidden()


def test_replacing_the_image_asks_first(page: Page, kanji_url, upload):
    uploads = []
    page.on("request", lambda request: uploads.append(request) if request.url.endswith("/render") else None)
    page.goto(kanji_url)
    upload()
    with page.expect_file_chooser() as chooser:
        page.click("text=Replace image")
    chooser.value.set_files(KANJI_IMAGE)
    question = answer_question(page, is_confirmed=False)
    assert question == "Replace the current image? Each analysis holds exactly one render."
    expect(page.locator(".kanji-box")).to_be_visible()
    with page.expect_file_chooser() as chooser:
        page.click("text=Replace image")
    chooser.value.set_files(KANJI_IMAGE)
    with page.expect_response("**/render") as response:
        answer_question(page)
    assert response.value.ok
    assert len(uploads) == 2  # none for the declined question
    expect(page.locator(".kanji-box")).to_be_visible()


def test_desktop_has_no_touch_controls(page: Page, kanji_url, upload):
    page.goto(kanji_url)
    expect(page.locator("#kanji-sources")).to_be_hidden()
    expect(page.locator("#session-view")).to_be_hidden()
    upload()
    expect(page.locator(".topbar")).to_be_hidden()
    page.locator(".kanji").first.click()  # a click opens no sheet, the hover box shows the details
    expect(page.locator("#sheet")).to_be_hidden()
    expect(page.locator("#popover")).to_be_visible()


def test_narrow_desktop_window_uses_the_drawer_and_the_hover_box(page: Page, kanji_url, upload):
    page.set_viewport_size({"width": 600, "height": 800})
    page.goto(kanji_url)
    upload()
    page.click("#drawer-toggle")
    expect(page.locator("#sidebar")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#sidebar")).to_be_hidden()
    page.locator(".kanji").first.hover()
    expect(page.locator("#popover")).to_be_visible()
    page.click("#drawer-toggle")
    page.set_viewport_size({"width": 1200, "height": 800})  # back to the desktop layout: nothing stays blocked
    page.locator("#chat-input").click(timeout=2000)
