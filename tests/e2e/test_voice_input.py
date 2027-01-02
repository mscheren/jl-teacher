"""Voice input (voice-bar.js, conversation-input.js, recorder.js) with the fake microphone of Chromium."""

import re
import threading

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.web.speech import NO_SPEECH
from tests.fakes import PARTNER_REPLY, SPOKEN_TEXT

pytestmark = pytest.mark.e2e

BUTTON = "#conversation-form .voice-button"
STATUS = "#conversation-form .voice-status"
INPUT = "#conversation-text"
# Counts the open microphones: tracks that were handed out and not stopped
COUNT_MICROPHONES = """() => {
  const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  window.tracks = [];
  navigator.mediaDevices.getUserMedia = async (options) => {
    const stream = await open(options);
    window.tracks.push(...stream.getTracks());
    return stream;
  };
}"""
FAILING_MICROPHONE = "navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('x', '%s'); }"
OPEN_MICROPHONES = "window.tracks.filter((track) => track.readyState === 'live').length"


@pytest.fixture
def start(page: Page, app_url) -> Page:
    page.goto(f"{app_url}/#/conversation")
    expect(page.locator(BUTTON)).to_be_focused()
    page.evaluate(COUNT_MICROPHONES)
    return page


def _record(page: Page) -> None:
    page.locator(BUTTON).click()
    expect(page.locator(STATUS)).to_have_text("Click to stop")
    page.locator(BUTTON).click()


@pytest.fixture
def held_text(transcriber, monkeypatch):
    """Holds the recognized text back until the event is set."""
    release = threading.Event()
    transcribe = transcriber.transcribe

    def respond(recording):
        assert release.wait(10)
        return transcribe(recording)

    monkeypatch.setattr(transcriber, "transcribe", respond)
    yield release
    release.set()


def test_recognized_text_is_confirmed_before_it_is_sent(start: Page, transcriber, llm):
    expect(start.locator(INPUT)).to_be_hidden()
    start.locator(BUTTON).click()
    expect(start.get_by_role("button", name="Stop recording")).to_be_visible()
    expect(start.locator("#conversation-form .recording-time")).to_have_text("0:01 / 2:00")
    assert start.evaluate(OPEN_MICROPHONES) == 1
    start.locator(BUTTON).click()
    expect(start.locator(INPUT)).to_have_value(SPOKEN_TEXT)
    expect(start.locator(INPUT)).to_be_focused()
    start.wait_for_function(f"{OPEN_MICROPHONES} === 0")
    assert transcriber.calls[0].mime == "audio/webm"
    assert len(transcriber.calls[0].data) > 1000
    assert llm.calls == []
    start.fill(INPUT, "ラーメンを2つください。")
    start.keyboard.press("Enter")
    expect(start.locator(".message.user .message-text")).to_have_text("ラーメンを2つください。")
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    expect(start.locator(BUTTON)).to_be_focused()  # ready for the next recording
    expect(start.locator(INPUT)).to_be_hidden()


def test_conversation_with_the_keyboard_only(start: Page, transcriber):
    for count in (1, 2):
        start.keyboard.press("Space")
        expect(start.locator(STATUS)).to_have_text("Click to stop")
        start.keyboard.press("Space")
        expect(start.locator(INPUT)).to_be_focused()
        start.keyboard.press("Enter")
        expect(start.locator(".message.assistant .message-text")).to_have_count(count)
        expect(start.locator(BUTTON)).to_be_focused()
    assert len(transcriber.calls) == 2


def test_record_again_replaces_the_text(start: Page, transcriber):
    _record(start)
    expect(start.locator(INPUT)).to_have_value(SPOKEN_TEXT)
    transcriber.text = "ビールをください。"
    start.get_by_role("button", name="Record again").click()
    expect(start.locator(STATUS)).to_have_text("Click to stop")
    start.locator(BUTTON).click()
    expect(start.locator(INPUT)).to_have_value("ビールをください。")


def test_text_is_sent_automatically(start: Page):
    start.get_by_label("Send automatically").check()
    _record(start)
    expect(start.locator(".message.user .message-text")).to_have_text(SPOKEN_TEXT)
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    expect(start.locator(BUTTON)).to_be_enabled()
    start.reload()
    expect(start.get_by_label("Send automatically")).to_be_checked()


def test_automatically_sent_text_returns_if_the_answer_fails(start: Page, llm):
    llm.fail.add("ConversationTurn")
    start.get_by_label("Send automatically").check()
    _record(start)
    expect(start.locator("#toast")).to_contain_text("The Gemini API is currently unavailable.")
    expect(start.locator(INPUT)).to_have_value(SPOKEN_TEXT)
    llm.fail.clear()
    start.locator("#conversation-send").click()
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)


def test_silence_and_failed_recognition(start: Page, transcriber):
    transcriber.text = ""
    _record(start)
    expect(start.locator("#toast")).to_have_text(str(NO_SPEECH))
    expect(start.locator(STATUS)).to_have_text("Click to speak")
    transcriber.fail = True
    _record(start)
    expect(start.locator("#toast")).to_contain_text("The Gemini API is currently unavailable.")
    expect(start.locator(".session-item")).to_have_count(0)


def test_cancel_a_recording(start: Page, transcriber):
    start.locator(BUTTON).click()
    expect(start.locator(STATUS)).to_have_text("Click to stop")
    start.get_by_role("button", name="Cancel").click()
    expect(start.locator(STATUS)).to_have_text("Click to speak")
    expect(start.locator("#conversation-form .recording-time")).to_be_hidden()
    start.wait_for_function(f"{OPEN_MICROPHONES} === 0")
    assert transcriber.calls == []


def test_cancel_the_recognition(start: Page, held_text, transcriber):
    _record(start)
    expect(start.locator(STATUS)).to_have_text("Recognizing speech...")
    expect(start.locator(BUTTON)).to_be_disabled()
    start.get_by_role("button", name="Cancel").click()
    expect(start.locator(STATUS)).to_contain_text("was not recognized yet")
    with start.expect_response("**/api/transcriptions"):
        held_text.set()
    expect(start.locator(INPUT)).to_have_value("")
    start.get_by_role("button", name="Try again").click()
    expect(start.locator(INPUT)).to_have_value(SPOKEN_TEXT)


def test_leaving_the_page_ends_the_recording(start: Page, transcriber):
    start.locator(BUTTON).click()
    expect(start.locator(STATUS)).to_have_text("Click to stop")
    start.locator(".feature-item", has_text="Kanji Renderer").click()
    expect(start.locator("[data-start=kanji]")).to_be_visible()
    start.wait_for_function(f"{OPEN_MICROPHONES} === 0")
    start.locator(".feature-item", has_text="Conversation Partner").click()
    expect(start.locator(STATUS)).to_have_text("Click to speak")
    assert transcriber.calls == []


def test_android_app_in_the_background_stops_recording_and_playing(start: Page, held_text, transcriber):
    start.locator(BUTTON).click()
    expect(start.locator(STATUS)).to_have_text("Click to stop")
    start.evaluate("window.jlTeacher.pause()")
    expect(start.locator(STATUS)).to_have_text("Click to speak")
    start.wait_for_function(f"{OPEN_MICROPHONES} === 0")
    assert transcriber.calls == []
    _record(start)
    expect(start.locator(STATUS)).to_have_text("Recognizing speech...")
    start.evaluate("window.jlTeacher.pause()")  # a finished recording is still recognized
    held_text.set()
    expect(start.locator(INPUT)).to_have_value(SPOKEN_TEXT)
    start.locator("#conversation-send").click()
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    start.evaluate("window.jlTeacher.pause()")
    expect(start.locator("[data-state]")).to_have_count(0)


def test_recording_ends_after_the_time_limit(page: Page, app_url, transcriber):
    page.clock.install()
    page.goto(f"{app_url}/#/conversation")
    page.locator(BUTTON).click()
    expect(page.locator(STATUS)).to_have_text("Click to stop")
    page.clock.fast_forward("02:01")
    expect(page.locator(INPUT)).to_have_value(SPOKEN_TEXT)
    assert len(transcriber.calls) == 1


def test_playback_stops_and_is_not_possible_during_a_recording(start: Page):
    _record(start)
    start.locator("#conversation-send").click()
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    start.locator(BUTTON).click()
    expect(start.locator(STATUS)).to_have_text("Click to stop")
    expect(start.locator("[data-state]")).to_have_count(0)
    expect(start.locator(".play-button").last).to_be_disabled()
    start.get_by_role("button", name="Cancel").click()
    expect(start.locator(".play-button").last).to_be_enabled()


@pytest.mark.parametrize(
    ("script", "message"),
    [
        (FAILING_MICROPHONE % "NotAllowedError", "The microphone is blocked."),
        (FAILING_MICROPHONE % "NotFoundError", "No microphone was found."),
        (FAILING_MICROPHONE % "AbortError", "The microphone could not be started."),
        ("Object.defineProperty(navigator, 'mediaDevices', { value: undefined })", "only on localhost or with HTTPS"),
    ],
)
def test_no_access_to_the_microphone(start: Page, script, message):
    start.evaluate(f"() => {{ {script} }}")
    start.locator(BUTTON).click()
    expect(start.locator("#toast")).to_contain_text(message)
    expect(start.locator(BUTTON)).to_be_enabled()
    start.get_by_role("button", name="Type instead").click()
    expect(start.locator(INPUT)).to_be_focused()


def test_input_mode_is_kept_and_a_typed_text_survives_the_switch(start: Page):
    start.get_by_role("button", name="Type instead").click()
    start.fill(INPUT, "注文")
    start.get_by_role("button", name="Speak instead").click()
    expect(start.locator(INPUT)).to_have_value("注文")
    expect(start.get_by_role("button", name="Record again")).to_be_visible()
    start.reload()
    expect(start.locator(INPUT)).to_have_value("注文")
    start.fill(INPUT, "")
    start.reload()
    expect(start.locator(BUTTON)).to_be_visible()
    start.get_by_role("button", name="Type instead").click()
    start.reload()
    expect(start.locator(INPUT)).to_be_focused()
    expect(start.locator(BUTTON)).to_be_hidden()


def test_other_language_is_answered_in_japanese(start: Page, transcriber, llm):
    transcriber.text = "Can you speak English?"
    _record(start)
    start.locator("#conversation-send").click()
    expect(start.locator(".message.assistant .message-text")).to_have_text(re.compile("日本語でお願いします"))
    assert llm.calls == []


CORRECTION = "#correction-start"


@pytest.fixture
def correction_start(page: Page, app_url) -> Page:
    page.goto(f"{app_url}/#/correction")
    expect(page.locator(f"{CORRECTION} textarea")).to_be_focused()
    page.evaluate(COUNT_MICROPHONES)
    return page


def _dictate(page: Page) -> None:
    page.locator(CORRECTION).get_by_role("button", name="Speak").click()
    expect(page.locator(f"{CORRECTION} textarea")).to_be_hidden()
    expect(page.locator(f"{CORRECTION} .voice-status")).to_have_text("Click to stop")
    page.locator(CORRECTION).get_by_role("button", name="Stop recording").click()


def test_text_for_the_correction_can_be_dictated(correction_start: Page, transcriber, llm):
    text = correction_start.locator(f"{CORRECTION} textarea")
    expect(correction_start.locator(f"{CORRECTION} .voice-bar")).to_be_hidden()
    text.fill("昨日。")
    _dictate(correction_start)
    expect(text).to_have_value(f"昨日。{SPOKEN_TEXT}")
    expect(text).to_be_focused()
    text.evaluate("(node) => node.setSelectionRange(0, 3)")
    transcriber.text = "今日。"
    _dictate(correction_start)
    expect(text).to_have_value(f"今日。{SPOKEN_TEXT}")  # the selection is replaced
    assert llm.calls == []  # only the button checks the text
    correction_start.get_by_role("button", name="Check").click()
    expect(correction_start.locator("#correction-area").locator(".corrected-text, .form-error")).to_be_visible()
    assert llm.calls[0][1][1]["content"] == f"今日。{SPOKEN_TEXT}"


def test_failed_dictation_keeps_the_text(correction_start: Page, transcriber):
    text = correction_start.locator(f"{CORRECTION} textarea")
    text.fill("昨日。")
    transcriber.text = ""
    _dictate(correction_start)
    expect(correction_start.locator("#toast")).to_have_text(str(NO_SPEECH))
    expect(text).to_have_value("昨日。")
    correction_start.locator(CORRECTION).get_by_role("button", name="Speak").click()
    correction_start.get_by_role("button", name="Cancel").click()
    expect(text).to_have_value("昨日。")
    expect(text).to_be_focused()
    correction_start.wait_for_function(f"{OPEN_MICROPHONES} === 0")


def test_leaving_the_correction_ends_the_recording(correction_start: Page, transcriber):
    correction_start.locator(CORRECTION).get_by_role("button", name="Speak").click()
    expect(correction_start.locator(f"{CORRECTION} .voice-status")).to_have_text("Click to stop")
    correction_start.locator("#new-session").click()
    expect(correction_start.locator("#correction-area textarea")).to_be_focused()
    correction_start.wait_for_function(f"{OPEN_MICROPHONES} === 0")
    assert transcriber.calls == []
