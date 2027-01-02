"""Phone layout and touch input (mobile.css, device.js, drawer.js, sheet.js, shell.js, image-source.js, downscale.js)"""

import base64
import struct
from pathlib import Path

import pytest
from playwright.sync_api import FilePayload, Page, expect

from jl_teacher.llm.schemas.lookup import Lookup
from jl_teacher.llm.schemas.summary import ConversationSummary
from tests.e2e.conftest import KANJI_IMAGE, RENDERED, answer_question
from tests.fakes import LEARNER_TEXT, SPOKEN_TEXT, STREAMED_ANSWER, SUGGESTED, conversation_summary, lookup, lookup_word

pytestmark = pytest.mark.e2e

MAX_PIXELS = 2048 * 2048
IMAGE_SIZE = """async () => {
  const image = document.querySelector(".render-image img");
  await image.decode();
  return [image.naturalWidth, image.naturalHeight];
}"""
MAKE_JPEG = """([width, height]) => {
  const canvas = Object.assign(document.createElement("canvas"), { width, height });
  canvas.getContext("2d").fillRect(0, 0, width / 2, height);
  return canvas.toDataURL("image/jpeg").split(",")[1];
}"""


@pytest.fixture
def browser_context_args(browser_context_args, playwright):
    return {**browser_context_args, **playwright.devices["Pixel 7"]}


@pytest.fixture
def rendered(page: Page, kanji_url) -> Page:
    """The app with one session, uploaded with the camera button."""
    page.goto(kanji_url)
    with page.expect_file_chooser() as chooser:
        page.locator("[data-start=kanji]").get_by_role("button", name="Take photo").tap()
    chooser.value.set_files(KANJI_IMAGE)
    page.wait_for_selector(RENDERED)
    return page


def _jpeg(page: Page, width: int, height: int, orientation: int = 1) -> FilePayload:
    """A JPEG as a phone camera writes it: sensor pixels plus an EXIF orientation."""
    data = base64.b64decode(page.evaluate(MAKE_JPEG, [width, height]))
    tiff = b"MM\x00\x2a\x00\x00\x00\x08\x00\x01" + struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + bytes(4)
    exif = b"Exif\x00\x00" + tiff
    segment = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    return {"name": "photo.jpg", "mimeType": "image/jpeg", "buffer": data[:2] + segment + data[2:]}


def _overflow(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def _back(page: Page) -> bool:
    return page.evaluate("window.jlTeacher.back()")


def test_start_page_offers_camera_and_picker(page: Page, kanji_url):
    page.goto(kanji_url)
    start = page.locator("[data-start=kanji]")
    expect(start.get_by_role("button", name="Take photo")).to_be_visible()
    expect(start.get_by_role("button", name="Choose image")).to_be_visible()
    expect(page.locator("#kanji-dropzone")).to_be_hidden()
    expect(page.locator("#session-view")).to_be_hidden()
    expect(start).not_to_contain_text("Ctrl+V", use_inner_text=True)
    assert page.locator("#file-camera").get_attribute("capture") == "environment"


def test_photo_is_rendered_in_one_column_without_overflow(rendered: Page):
    image = rendered.locator(".render-image").bounding_box()
    box = rendered.locator(".kanji-box").bounding_box()
    assert image is not None and box is not None
    assert box["y"] >= image["y"] + image["height"]
    assert _overflow(rendered) <= 0


def test_drawer_opens_and_closes(rendered: Page):
    sidebar = rendered.locator("#sidebar")
    toggle = rendered.locator("#drawer-toggle")
    expect(sidebar).to_be_hidden()
    toggle.tap()
    expect(sidebar).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    rendered.touchscreen.tap(400, 500)  # the backdrop, right of the drawer
    expect(sidebar).to_be_hidden()
    toggle.tap()
    rendered.locator(".session-item").tap()  # the open session: the address does not change
    expect(sidebar).to_be_hidden()


def test_function_from_the_drawer(page: Page, app_url):
    page.goto(app_url)
    page.locator("#drawer-toggle").tap()
    expect(page.locator("#new-session")).to_be_hidden()
    page.locator(".feature-item", has_text="Kanji Renderer").tap()
    expect(page.locator("#sidebar")).to_be_hidden()
    expect(page.locator("[data-start=kanji]")).to_be_visible()
    assert _overflow(page) <= 0


def test_version_in_the_drawer(rendered: Page):
    rendered.locator("#drawer-toggle").tap()
    expect(rendered.locator("#app-version")).to_have_text("v1.2.3")
    expect(rendered.locator("#app-version")).to_be_in_viewport(ratio=1)


def test_new_session_from_the_drawer(rendered: Page):
    rendered.locator("#drawer-toggle").tap()
    rendered.locator("#new-session").tap()
    expect(rendered.locator("#sidebar")).to_be_hidden()
    expect(rendered.locator("#render-area").get_by_role("button", name="Take photo")).to_be_visible()


def test_rename_and_delete_buttons_are_visible_without_hover(rendered: Page):
    rendered.locator("#drawer-toggle").tap()
    rendered.locator("#new-session").tap()
    rendered.locator("#drawer-toggle").tap()
    inactive = rendered.locator(".session-item:not(.active)")
    expect(inactive).to_have_count(1)
    expect(inactive.get_by_role("button", name="Delete")).to_be_visible()


def test_tap_on_kanji_opens_the_sheet(rendered: Page):
    rendered.locator(".kanji", has_text="日").tap()
    sheet = rendered.locator("#sheet")
    expect(sheet).to_be_visible()
    for text in ("day, sun", "ニチ、ジツ", "Source: Jotoba"):
        expect(sheet).to_contain_text(text)
    expect(rendered.locator("#popover")).to_be_hidden()
    sheet.get_by_role("button", name="Close").tap()
    expect(sheet).to_be_hidden()
    rendered.locator(".kanji", has_text="本").tap()
    expect(sheet).to_contain_text("book, present")
    rendered.touchscreen.tap(200, 60)  # the backdrop
    expect(sheet).to_be_hidden()


def test_replace_image_asks_for_the_source(rendered: Page):
    rendered.get_by_role("button", name="Replace image").tap()
    sheet = rendered.locator("#sheet")
    with rendered.expect_file_chooser():
        sheet.get_by_role("button", name="Take photo").tap()
    expect(sheet).to_be_hidden()


def test_chat_with_photo_and_enter_for_a_new_line(rendered: Page):
    rendered.locator("#chat-attach").tap()
    with rendered.expect_file_chooser() as chooser:
        rendered.locator("#sheet").get_by_role("button", name="Take photo").tap()
    chooser.value.set_files(KANJI_IMAGE)
    expect(rendered.locator(".attachment")).to_have_count(1)
    text = rendered.locator("#chat-input")
    text.fill("Line 1")
    text.press("Enter")
    expect(text).to_have_value("Line 1\n")
    rendered.locator("#chat-send").tap()
    expect(rendered.locator(".message.user img")).to_have_count(1)
    expect(rendered.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)
    expect(rendered.locator(".message.assistant")).to_be_in_viewport(ratio=1)


def test_composer_stays_at_the_bottom(rendered: Page):
    height = rendered.evaluate("window.innerHeight")
    for position in ("0", "document.querySelector('.main').scrollHeight"):
        rendered.evaluate(f"document.querySelector('.main').scrollTop = {position}")
        box = rendered.locator("#chat-form").bounding_box()
        assert box is not None
        assert abs(box["y"] + box["height"] - height) <= 1


def test_touch_targets_are_large_enough(rendered: Page):
    rendered.locator("#drawer-toggle").tap()
    for button in rendered.locator("button:visible, .feature-item:visible").all():
        box = button.bounding_box()
        assert box is not None
        assert box["height"] >= 44 and box["width"] >= 44, button.get_attribute("aria-label")


def test_corrected_text_can_be_copied(page: Page, app_url):
    page.goto(f"{app_url}/#/correction")
    page.locator("#correction-start textarea").fill(LEARNER_TEXT)
    page.locator("#correction-start [type=submit]").tap()
    box = page.locator(".clean-text .copy-button").bounding_box()
    assert box is not None and box["height"] >= 44 and box["width"] >= 44
    assert _overflow(page) <= 0


def test_dictionary_entry(page: Page, app_url, llm):
    llm.responses[Lookup] = lambda: lookup(lookup_word(term="来る", reading="くる", example="あ" * 80))
    page.goto(f"{app_url}/#/dictionary")
    page.locator("#dictionary-start textarea").fill("x" * 200)
    page.get_by_role("button", name="Search").tap()
    more = page.locator(".entry summary")
    expect(more).to_be_visible()
    box = more.bounding_box()
    assert box is not None and box["height"] >= 44
    more.tap()
    expect(page.locator(".entry details ol")).to_be_visible()
    box = page.locator(".entry .copy-button").bounding_box()
    assert box is not None and box["height"] >= 44 and box["width"] >= 44
    main = "document.querySelector('.main')"
    assert page.evaluate(f"{main}.scrollWidth - {main}.clientWidth") == 0


@pytest.fixture
def talking(always_played, page: Page, app_url) -> Page:
    """The app with one answered message in a conversation."""
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").tap()
    page.locator("#conversation-text").fill("注文お願いします。")
    page.locator("#conversation-send").tap()
    expect(page.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    return page


def test_conversation_fits_on_the_phone(talking: Page):
    height = talking.evaluate("window.innerHeight")
    for text in ("ラーメンをください。", "ビールもください。", "以上です。", "お会計お願いします。"):
        talking.locator("#conversation-text").fill(text)
        talking.locator("#conversation-send").tap()
        expect(talking.locator(".message.user", has_text=text).locator(".play-button")).to_be_visible()
    expect(talking.locator(".message.assistant").last).to_be_in_viewport(ratio=1)
    form = talking.locator("#conversation-form").bounding_box()
    end = talking.locator("#conversation-end").bounding_box()
    assert form is not None and end is not None
    assert form["y"] + form["height"] <= end["y"]
    assert abs(end["y"] + end["height"] - height) <= 1
    talking.evaluate("document.querySelector('.main').scrollTop = 0")
    form = talking.locator("#conversation-form").bounding_box()
    assert form is not None and abs(form["y"] + form["height"] - height) <= 1  # stays in view
    assert _overflow(talking) <= 0


def _scroll_to_end(page: Page) -> None:
    page.evaluate("document.querySelector('.main').scrollTop = document.querySelector('.main').scrollHeight")
    assert page.evaluate("document.querySelector('.main').scrollTop") > 0


def test_pages_open_at_the_top(rendered: Page, kanji_url):
    scrolled = "document.querySelector('.main').scrollTop"
    session = rendered.url
    rendered.set_viewport_size({"width": 412, "height": 400})  # so that every page can scroll
    _scroll_to_end(rendered)
    for address, content in (
        (kanji_url.replace("kanji", "settings"), "#settings-area .settings-form"),
        (kanji_url.replace("#/kanji", "#/"), "#start-page"),
        (session, RENDERED),
    ):
        rendered.evaluate("(address) => { location.href = address; }", address)
        expect(rendered.locator(content).first).to_be_visible()
        assert rendered.evaluate(scrolled) == 0
        _scroll_to_end(rendered)
    rendered.evaluate("document.querySelector('#new-session').click()")
    expect(rendered).not_to_have_url(session)
    assert rendered.evaluate(scrolled) == 0


def test_conversation_opens_at_the_last_message(talking: Page):
    for text in ("ラーメンをください。", "ビールもください。", "以上です。"):
        talking.locator("#conversation-text").fill(text)
        talking.locator("#conversation-send").tap()
        expect(talking.locator(".message.user", has_text=text).locator(".play-button")).to_be_visible()
    conversation = talking.url
    talking.evaluate("location.hash = '#/settings'")
    expect(talking.locator("[data-page=settings]")).to_be_visible()
    talking.evaluate("(address) => { location.href = address; }", conversation)
    expect(talking.locator(".message.assistant").last).to_be_in_viewport(ratio=1)
    assert talking.evaluate("document.querySelector('.main').scrollTop") > 0


def test_touch_targets_of_the_conversation_are_large_enough(talking: Page):
    talking.locator("#voice-select").wait_for()
    in_conversation = talking.locator("#conversation button:visible, #voice-select").all()
    talking_boxes = [target.bounding_box() for target in in_conversation]
    talking.evaluate("window.jlTeacher.back()")
    expect(talking.locator("[data-start=conversation]")).to_be_visible()
    start_boxes = [
        box.bounding_box() for box in talking.locator("[data-start=conversation] button:visible, .voice-option").all()
    ]
    assert len(talking_boxes) == 10 and len(start_boxes) == 7
    assert all(box and box["height"] >= 44 and box["width"] >= 44 for box in talking_boxes + start_boxes)
    assert _overflow(talking) <= 0


def test_summary_on_the_phone(talking: Page, llm):
    llm.responses[ConversationSummary] = lambda: conversation_summary(corrections=[])
    talking.get_by_role("button", name="Wrap Up Conversation").tap()
    expect(talking.locator(".conversation-summary h2")).to_be_in_viewport()
    assert _overflow(talking) <= 0
    resume = talking.get_by_role("button", name="Resume Conversation")
    box = resume.bounding_box()
    assert box is not None and box["height"] >= 44
    resume.tap()
    answer_question(talking)
    expect(talking.locator("#conversation-text")).to_be_in_viewport()


@pytest.mark.parametrize("small", [False, True])
def test_answer_assistant_on_the_phone(talking: Page, small):
    if small:
        talking.set_viewport_size({"width": 320, "height": 600})
    talking.get_by_role("button", name="Answer Assistant").tap()
    sheet = talking.locator("#sheet")
    expect(sheet.locator("textarea")).not_to_be_focused()  # the keyboard would cover the window
    sheet.locator("textarea").fill("One ramen")
    sheet.get_by_role("button", name="Suggest").tap()
    expect(sheet.locator(".suggestion")).to_have_count(3)
    expect(sheet.locator("textarea")).not_to_be_focused()
    boxes = [button.bounding_box() for button in sheet.locator("button:visible").all()]
    assert all(box and box["height"] >= 44 and box["width"] >= 44 for box in boxes)
    sheet.locator("[type=submit]").evaluate("(node) => { node.textContent = 'A very long label in any language'; }")
    assert sheet.locator(".answer-assistant").evaluate("(node) => node.scrollWidth - node.clientWidth") <= 0
    assert _overflow(talking) <= 0
    assert _back(talking)
    expect(sheet).to_be_hidden()
    talking.get_by_role("button", name="Answer Assistant").tap()
    sheet.locator(".suggestion").first.tap()
    expect(talking.locator("#conversation-text")).to_have_value(SUGGESTED[0])
    expect(talking.locator("#conversation-text")).not_to_be_focused()


@pytest.mark.parametrize("small", [False, True])
def test_voice_input_on_the_phone(page: Page, app_url, small):
    if small:
        page.set_viewport_size({"width": 320, "height": 600})
    page.goto(f"{app_url}/#/conversation")
    button = page.locator("#conversation-form .voice-button")
    for box in (
        button.bounding_box(),
        page.locator("#use-text").bounding_box(),
        page.locator(".auto-send").bounding_box(),
    ):
        assert box is not None and box["height"] >= 44
    expect(page.locator("#conversation-form .voice-status")).to_have_text("Tap to speak")
    assert _overflow(page) <= 0
    button.tap()
    expect(page.locator("#conversation-form .voice-status")).to_have_text("Tap to stop")
    assert _overflow(page) <= 0
    button.tap()
    text = page.locator("#conversation-text")
    expect(text).to_have_value(SPOKEN_TEXT)
    expect(text).not_to_be_focused()  # the keyboard would cover the page
    page.locator("#conversation-send").tap()
    expect(page.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    expect(button).to_be_in_viewport(ratio=1)
    assert _overflow(page) <= 0


def test_setup_on_the_phone(page: Page, app_url):
    page.set_viewport_size({"width": 320, "height": 600})
    page.goto(f"{app_url}/#/setup")
    targets = page.locator("#setup-area :is(a, button, input)")
    expect(targets).to_have_count(4)
    assert all(box and box["height"] >= 44 for box in [target.bounding_box() for target in targets.all()])
    assert _overflow(page) <= 0


def test_error_does_not_cover_the_input_above_the_keyboard(page: Page, app_url, transcriber):
    transcriber.text = ""
    page.set_viewport_size({"width": 412, "height": 527})  # Pixel 7 with an open keyboard
    page.goto(f"{app_url}/#/conversation")
    button = page.locator("#conversation-form .voice-button")
    button.tap()
    expect(page.locator("#conversation-form .voice-status")).to_have_text("Tap to stop")
    button.tap()
    expect(page.locator("#toast")).to_be_visible()
    page.locator("#use-text").tap()
    page.locator("#conversation-send").tap(trial=True, timeout=1000)
    page.locator("#use-voice").tap(trial=True, timeout=1000)


def test_back_closes_sheet_then_drawer_then_session(rendered: Page):
    rendered.locator(".kanji").first.tap()
    assert _back(rendered) is True
    expect(rendered.locator("#sheet")).to_be_hidden()
    rendered.locator("#drawer-toggle").tap()
    assert _back(rendered) is True
    expect(rendered.locator("#sidebar")).to_be_hidden()
    assert _back(rendered) is True
    expect(rendered.locator("[data-start=kanji]")).to_be_visible()
    assert _back(rendered) is True
    expect(rendered.locator("#start-page")).to_be_visible()
    assert _back(rendered) is False  # nothing left: the Android app closes


def _upload(page: Page, photo: FilePayload | Path) -> tuple[int, int]:
    """Upload on the start page and return the size of the stored image."""
    with page.expect_file_chooser() as chooser:
        page.locator("[data-start=kanji]").get_by_role("button", name="Take photo").tap()
    chooser.value.set_files(photo)
    page.wait_for_selector(RENDERED)
    width, height = page.evaluate(IMAGE_SIZE)
    return width, height


def test_large_photo_is_scaled_down_and_upright(page: Page, kanji_url):
    page.goto(kanji_url)
    width, height = _upload(page, _jpeg(page, 4000, 3000, orientation=6))  # 6: rotated by 90 degrees
    assert width * height <= MAX_PIXELS * 1.001
    assert height > width
    assert abs(height / width - 4 / 3) < 0.01


def test_long_screenshot_keeps_a_readable_width(page: Page, kanji_url):
    page.goto(kanji_url)
    width, _ = _upload(page, _jpeg(page, 1080, 6000))
    assert width > 800


def test_small_image_is_uploaded_unchanged(page: Page, app_url, kanji_url):
    page.goto(kanji_url)
    _upload(page, KANJI_IMAGE)
    path = page.locator(".render-image img").get_attribute("src")
    assert page.request.get(f"{app_url}{path}").body() == KANJI_IMAGE.read_bytes()


def test_correction_on_a_phone(page: Page, app_url):
    page.goto(f"{app_url}/#/correction")
    text = page.locator("#correction-start textarea")
    text.fill(LEARNER_TEXT)
    text.press("Enter")
    expect(text).to_have_value(f"{LEARNER_TEXT}\n")
    page.get_by_role("button", name="Check").tap()
    page.locator(".edit.error").nth(1).tap()
    sheet = page.locator("#sheet")
    expect(sheet).to_contain_text("行かないでした → 行きませんでした")
    expect(sheet).to_contain_text("過去の否定の形です。")
    expect(page.locator("#popover")).to_be_hidden()
    assert _back(page) is True
    expect(sheet).to_be_hidden()
    assert _overflow(page) <= 0
