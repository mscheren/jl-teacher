"""Leaving a session while its request is running (running.js): chat, Kanji, correction and conversation."""

import json

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import RENDERED
from tests.fakes import FIRST_PIECE, LEARNER_TEXT, PARTNER_REPLY, STREAMED_ANSWER, UNAVAILABLE

pytestmark = pytest.mark.e2e

QUESTION = "What does 駅 mean?"
SESSION = ".session-item"


@pytest.fixture
def chat(page: Page, kanji_url) -> Page:
    """An open Kanji session without an image."""
    page.goto(kanji_url)
    page.click("#new-session")
    expect(page.locator(SESSION)).to_have_count(1)
    return page


def _ask(page: Page, question: str = QUESTION) -> None:
    page.fill("#chat-input", question)
    page.keyboard.press("Enter")


def _leave(page: Page) -> None:
    """Open the start page of the function."""
    page.locator(".feature-item.active").click()
    expect(page.locator("#session-view")).to_be_hidden()


def _open(page: Page, index: int = 0) -> None:
    page.locator(SESSION).nth(index).click()
    expect(page.locator("#session-view")).to_be_visible()


def _drop_image(page: Page, dispatch_files) -> None:
    """Drop an image on the start page or into the open session."""
    is_open = page.locator("#session-view").is_visible()
    dispatch_files("#render-area" if is_open else "#kanji-dropzone", "drop")


def test_answer_continues_after_returning(chat: Page, hold):
    release = hold()
    _ask(chat)
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    _leave(chat)
    _open(chat)
    expect(chat.locator(".message.user")).to_have_text([QUESTION])
    expect(chat.locator(".message.assistant")).to_have_text([FIRST_PIECE])
    expect(chat.locator("#chat-send")).to_be_hidden()
    release.set()
    expect(chat.locator(".message.assistant")).to_have_text([STREAMED_ANSWER])
    expect(chat.locator(".message.user")).to_have_text([QUESTION])
    expect(chat.locator("#chat-send")).to_be_enabled()


def test_question_in_another_session_during_an_answer(chat: Page, hold):
    release = hold()
    _ask(chat, "First")
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    chat.click("#new-session")
    expect(chat.locator(SESSION)).to_have_count(2)
    expect(chat.locator(".message")).to_have_count(0)
    _ask(chat, "Second")
    expect(chat.locator(".message")).to_have_text(["Second", STREAMED_ANSWER])
    release.set()
    # the first session is named in the background, the open one is not changed
    expect(chat.locator(f"{SESSION} .name")).to_have_text(["Kanji questions", "Kanji questions"])
    expect(chat.locator(".message")).to_have_text(["Second", STREAMED_ANSWER])
    chat.locator(f"{SESSION}:not(.active)").click()  # a step back of the clock changes the order
    expect(chat.locator(".message")).to_have_text(["First", STREAMED_ANSWER])


def test_answer_is_shown_once_while_the_session_is_named(chat: Page, hold):
    answer, name = hold(), hold()
    _ask(chat)
    answer.set()
    expect(chat.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)
    _leave(chat)
    _open(chat)
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    expect(chat.locator("#session-title")).to_have_text("New analysis")
    name.set()
    expect(chat.locator("#session-title")).to_have_text("Kanji questions")
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_answer_that_ends_while_the_session_is_loaded(chat: Page, hold):
    release = hold()
    _ask(chat)
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    _leave(chat)
    outdated = []
    chat.route("**/api/sessions/1", lambda route: outdated.append((route, route.fetch())), times=1)
    chat.locator(SESSION).click()
    while not outdated:  # the server has answered without the end of the answer
        chat.wait_for_timeout(20)
    with chat.expect_event("requestfinished", lambda request: request.url.endswith("/messages")):
        release.set()
    route, response = outdated[0]
    assert len(response.json()["messages"]) == 1
    route.fulfill(response=response)
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_failed_answer_in_the_background(chat: Page, llm, hold):
    release = hold()
    _ask(chat)
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    _leave(chat)
    llm.fail.add("stream")
    release.set()
    expect(chat.locator("#toast")).to_have_text(UNAVAILABLE)
    _open(chat)
    expect(chat.locator(".message")).to_have_text([QUESTION, UNAVAILABLE])
    expect(chat.locator("#chat-input")).to_have_value("")
    llm.fail.clear()
    _ask(chat, "Again")
    expect(chat.locator(".message").last).to_have_text(STREAMED_ANSWER)


@pytest.mark.parametrize("leave", [False, True], ids=["open", "in the background"])
def test_question_that_is_not_accepted_returns_to_the_input(chat: Page, dispatch_files, leave):
    held = []
    chat.route("**/messages", held.append, times=1)
    dispatch_files("#chat-input", "paste")
    with chat.expect_request("**/messages"):  # sent after the image is decoded
        _ask(chat)
    expect(chat.locator(".message.user")).to_have_text(QUESTION)
    expect(chat.locator(".message.user img")).to_have_count(1)
    expect(chat.locator("#chat-input")).to_have_value("")
    expect(chat.locator(".attachment")).to_have_count(0)
    if leave:
        _leave(chat)
    else:
        chat.fill("#chat-input", "Typed meanwhile")
    held[0].fulfill(status=500, json={"error": "Internal error."})
    expect(chat.locator("#toast")).to_have_text("Internal error.")
    if leave:
        _open(chat)
    expect(chat.locator("#chat-input")).to_have_value(QUESTION if leave else f"{QUESTION}\nTyped meanwhile")
    expect(chat.locator(".message")).to_have_count(0)
    expect(chat.locator(".attachment")).to_have_count(1)
    chat.locator("#chat-send").click()
    expect(chat.locator(".message.assistant")).to_have_text(STREAMED_ANSWER)
    expect(chat.locator(".message.user img")).to_have_js_property("complete", True)


def test_text_typed_during_the_answer_is_kept(chat: Page, hold):
    release = hold()
    _ask(chat)
    chat.fill("#chat-input", "Next question")
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    chat.keyboard.press("Enter")  # not sent before the answer
    release.set()
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])
    expect(chat.locator("#chat-input")).to_have_value("Next question")


def test_interrupted_answer_is_an_error(chat: Page):
    question = {"id": 1, "role": "user", "content": QUESTION, "images": []}
    session = {"id": 1, "kind": "kanji", "name": "New analysis", "updated_at": "2026-01-01 12:00:00"}
    events = [{"type": "user", "message": question, "session": session}, {"type": "delta", "text": "This is"}]
    body = "".join(json.dumps(event) + "\n" for event in events)
    chat.route("**/messages", lambda route: route.fulfill(body=body))
    _ask(chat)
    expect(chat.locator(".message")).to_have_text([QUESTION, "The answer was interrupted. Please try again."])
    expect(chat.locator("#chat-send")).to_be_enabled()


def test_answer_continues_after_the_image_is_replaced(chat: Page, hold, dispatch_files):
    release = hold()
    _ask(chat)
    expect(chat.locator(".message.assistant")).to_have_text(FIRST_PIECE)
    _drop_image(chat, dispatch_files)
    chat.wait_for_selector(RENDERED)
    expect(chat.locator(".message")).to_have_text([QUESTION, FIRST_PIECE])
    release.set()
    expect(chat.locator(".message")).to_have_text([QUESTION, STREAMED_ANSWER])


def test_leaving_and_returning_during_the_recognition(page: Page, kanji_url, hold, dispatch_files, llm):
    page.goto(kanji_url)
    release = hold()
    _drop_image(page, dispatch_files)
    loading = page.locator("#render-area .loading")
    expect(loading).to_be_visible()
    _leave(page)
    _open(page)
    expect(loading).to_be_visible()
    _drop_image(page, dispatch_files)
    expect(page.locator("#toast")).to_have_text("The current image is still being analysed.")
    release.set()
    expect(page.locator(RENDERED)).to_be_visible()
    assert llm.kinds() == ["parse:KanjiRecognition"]


def test_second_image_during_the_recognition(page: Page, kanji_url, hold, dispatch_files):
    page.goto(kanji_url)
    release = hold()
    _drop_image(page, dispatch_files)
    expect(page.locator("#render-area .loading")).to_be_visible()
    _leave(page)
    _drop_image(page, dispatch_files)
    expect(page.locator(RENDERED)).to_be_visible()
    names = page.locator(f"{SESSION} .name")
    expect(names).to_have_text(["日本語を勉強します。", "New analysis"])
    release.set()
    expect(names).to_have_text(["日本語を勉強します。", "日本語を勉強します。"])
    page.locator(f"{SESSION}[data-id='1']").click()
    expect(page.locator(RENDERED)).to_be_visible()
    assert page.url.endswith("#/kanji/1")


@pytest.mark.parametrize("leave", [False, True], ids=["open", "in the background"])
def test_failed_recognition(page: Page, kanji_url, hold, dispatch_files, llm, leave):
    page.goto(kanji_url)
    release = hold()
    _drop_image(page, dispatch_files)
    expect(page.locator("#render-area .loading")).to_be_visible()
    if leave:
        _leave(page)
    llm.fail.add("KanjiRecognition")
    release.set()
    toast = page.locator("#toast")
    expect(toast).to_have_text(UNAVAILABLE)
    if leave:
        expect(toast).to_be_hidden(timeout=7000)
        _open(page)
        expect(toast).to_be_visible()  # the reason why the image is missing
    expect(page.locator("#render-area .dropzone")).to_be_visible()


def test_failed_check_in_the_background_returns_the_text(page: Page, app_url, hold, llm):
    page.goto(f"{app_url}/#/correction")
    release = hold()
    page.fill("#correction-start textarea", LEARNER_TEXT)
    page.keyboard.press("Enter")
    expect(page.locator("#correction-area .loading")).to_be_visible()
    _leave(page)
    llm.fail.add("Correction")
    release.set()
    expect(page.locator("#toast")).to_have_text(UNAVAILABLE)
    _open(page)
    expect(page.locator("#correction-area textarea")).to_have_value(LEARNER_TEXT)
    expect(page.locator("#correction-area").get_by_role("alert")).to_have_text(UNAVAILABLE)
    llm.fail.clear()
    page.get_by_role("button", name="Check").click()
    expect(page.locator(".corrected-text")).to_be_visible()


def test_failed_turn_in_the_background_returns_the_text(page: Page, app_url, hold, llm):
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    release = hold()
    page.fill("#conversation-text", "注文お願いします。")
    page.keyboard.press("Enter")
    expect(page.locator(".typing")).to_be_visible()
    _leave(page)
    expect(page.locator("#conversation-text")).to_have_value("")
    llm.fail.add("ConversationTurn")
    release.set()
    expect(page.locator("#toast")).to_have_text(UNAVAILABLE)
    expect(page.locator("#conversation-text")).to_have_value("")
    _open(page)
    expect(page.locator("#conversation-text")).to_have_value("注文お願いします。")
    llm.fail.clear()
    page.locator("#conversation-send").click()
    expect(page.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
