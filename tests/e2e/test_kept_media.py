"""Recordings and photos that were not recognized (kept-media.js) in all places that take them."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import RENDERED, answer_question
from tests.fakes import SPOKEN_TEXT, UNAVAILABLE

pytestmark = pytest.mark.e2e

PLACES = {
    "conversation": ("#conversation-form", "#conversation-text"),
    "correction": ("#correction-start", "#correction-start textarea"),
    "dictionary": ("#dictionary-start", "#dictionary-start textarea"),
    "focus": ("#capture-bar", "#capture-bar textarea"),
}
PHOTO = ".kept-photo"


def _speak(page: Page, root: str) -> None:
    page.locator(root).get_by_role("button", name="Speak").first.click()
    page.locator(root).get_by_role("button", name="Stop recording").click()


def _leave_and_return(page: Page, address: str) -> None:
    page.get_by_role("link", name="Settings").click()
    expect(page.locator("#settings-area form")).to_be_visible()
    page.evaluate("(address) => { location.hash = address; }", address)


@pytest.mark.parametrize("place", PLACES)
def test_recording_is_sent_again(page: Page, app_url, transcriber, place):
    root, text = PLACES[place]
    page.goto(f"{app_url}/#/{place}")
    transcriber.fail = True
    _speak(page, root)
    retry = page.locator(root).get_by_role("button", name="Try again")
    expect(retry).to_be_focused()
    expect(page.locator("#toast")).to_have_text(UNAVAILABLE)
    retry.click()
    expect(retry).to_be_focused()
    _leave_and_return(page, f"/{place}")
    expect(retry).to_be_visible()
    assert len(transcriber.calls) == 2  # only after a click
    transcriber.fail = False
    retry.click()
    expect(page.locator(text)).to_have_value(SPOKEN_TEXT)
    expect(retry).to_be_hidden()
    assert len({call.data for call in transcriber.calls}) == 1


def test_recording_is_discarded(page: Page, app_url, transcriber):
    page.goto(f"{app_url}/#/conversation")
    transcriber.fail = True
    _speak(page, "#conversation-form")
    page.get_by_role("button", name="Discard").click()
    expect(page.get_by_role("button", name="Speak")).to_be_focused()
    _leave_and_return(page, "/conversation")
    expect(page.get_by_role("button", name="Speak")).to_be_visible()
    expect(page.get_by_role("button", name="Try again")).to_be_hidden()


def test_written_text_stays_next_to_the_recording(page: Page, app_url, transcriber):
    page.goto(f"{app_url}/#/correction")
    text = page.locator("#correction-start textarea")
    text.fill("昨日。")
    transcriber.fail = True
    _speak(page, "#correction-start")
    expect(page.get_by_role("button", name="Try again")).to_be_visible()
    expect(text).to_be_visible()
    transcriber.fail = False
    page.get_by_role("button", name="Try again").click()
    expect(text).to_have_value(f"昨日。{SPOKEN_TEXT}")


def test_conversation_goes_on_while_a_recording_waits(page: Page, app_url, transcriber):
    page.goto(f"{app_url}/#/conversation")
    form, text = page.locator("#conversation-form"), page.locator("#conversation-text")
    _speak(page, "#conversation-form")
    expect(text).to_have_value(SPOKEN_TEXT)
    transcriber.fail = True
    form.get_by_role("button", name="Record again").click()
    form.get_by_role("button", name="Stop recording").click()
    retry = form.get_by_role("button", name="Try again")
    expect(retry).to_be_visible()
    expect(text).to_have_value(SPOKEN_TEXT)
    expect(page.get_by_role("button", name="Answer Assistant")).to_be_enabled()
    text.fill("はい。")
    transcriber.fail = False
    retry.click()
    expect(text).to_have_value(f"はい。\n{SPOKEN_TEXT}")
    expect(retry).to_be_hidden()


def test_recording_of_the_answer_assistant_is_kept(page: Page, app_url, transcriber):
    page.goto(f"{app_url}/#/conversation")
    sheet = page.locator("#sheet")
    page.get_by_role("button", name="Answer Assistant").click()
    transcriber.fail = True
    _speak(page, "#sheet")
    expect(sheet.get_by_role("button", name="Try again")).to_be_visible()
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    expect(page.locator("#conversation-form").get_by_role("button", name="Try again")).to_be_hidden()
    page.get_by_role("button", name="Answer Assistant").click()
    transcriber.fail = False
    sheet.get_by_role("button", name="Try again").click()
    expect(sheet.locator("textarea")).to_have_value(SPOKEN_TEXT)


def test_late_rejection_after_cancelling(page: Page, app_url, transcriber):
    page.goto(f"{app_url}/#/conversation")
    routes: list = []
    page.route("**/api/transcriptions", routes.append, times=1)
    _speak(page, "#conversation-form")
    page.get_by_role("button", name="Cancel").locator("visible=true").click()
    retry = page.locator("#conversation-form").get_by_role("button", name="Try again")
    expect(retry).to_be_visible()
    with page.expect_response("**/api/transcriptions"):
        routes[0].fulfill(status=422, json={"error": "No speech"})
    retry.click()
    expect(page.locator("#conversation-text")).to_have_value(SPOKEN_TEXT)


def test_photo_is_recognized_again(page: Page, kanji_url, dispatch_files, llm):
    page.goto(kanji_url)
    llm.fail = {"KanjiRecognition"}
    dispatch_files("#kanji-dropzone", "drop")
    photo = page.locator(PHOTO)
    expect(photo.locator("img")).to_be_visible()
    expect(page.locator("#toast")).to_have_text(UNAVAILABLE)
    _leave_and_return(page, page.url.split("#")[1])
    expect(photo).to_be_visible()
    llm.fail = set()
    photo.get_by_role("button", name="Try again").click()
    page.wait_for_selector(RENDERED)
    expect(photo).to_have_count(0)


def test_photo_is_discarded(page: Page, kanji_url, dispatch_files, llm):
    page.goto(kanji_url)
    dispatch_files("#kanji-dropzone", "drop")
    page.wait_for_selector(RENDERED)
    llm.fail = {"KanjiRecognition"}
    dispatch_files("#render-area", "drop")
    answer_question(page)
    expect(page.locator(PHOTO)).to_be_visible()
    expect(page.locator(RENDERED)).to_be_visible()  # the present image stays
    page.get_by_role("button", name="Discard").click()
    expect(page.locator(PHOTO)).to_have_count(0)
    expect(page.get_by_role("button", name="Replace image")).to_be_focused()
    page.reload()
    expect(page.locator(RENDERED)).to_be_visible()


def test_cancelled_photo_is_kept(page: Page, kanji_url, dispatch_files, hold):
    page.goto(kanji_url)
    hold()
    dispatch_files("#kanji-dropzone", "drop")
    page.locator("#render-area").get_by_role("button", name="Cancel").click()
    expect(page.locator(PHOTO)).to_be_visible()


def test_unusable_file_is_not_kept(page: Page, kanji_url):
    page.goto(kanji_url)
    with page.expect_file_chooser() as chooser:
        page.click("#kanji-dropzone")
    chooser.value.set_files({"name": "a.png", "mimeType": "image/png", "buffer": b"text"})
    expect(page.locator("#toast")).to_contain_text("Unsupported file type")
    expect(page.locator("#render-area .dropzone")).to_be_visible()
    expect(page.locator(PHOTO)).to_have_count(0)
