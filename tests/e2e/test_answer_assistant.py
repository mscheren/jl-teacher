"""Answer Assistant (answer-assistant.js): describe the next answer, choose a sentence, change it, send it."""

import json

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.suggestions import AnswerSuggestions
from jl_teacher.web.conversation import MAX_TURN_LENGTH
from tests.fakes import PARTNER_REPLY, SPOKEN_TEXT, SUGGESTED, UNAVAILABLE, answer_suggestions

pytestmark = pytest.mark.e2e

INPUT = "#conversation-text"
SHEET = "#sheet"
DESCRIPTION = f"{SHEET} textarea"
SUGGESTION = f"{SHEET} .suggestion"
WISH = "One ramen, please"


@pytest.fixture
def start(page: Page, app_url) -> Page:
    """The start page with text input."""
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    expect(page.locator(INPUT)).to_be_focused()
    return page


@pytest.fixture
def talking(start: Page) -> Page:
    """The app with one answered message."""
    start.fill(INPUT, "すみません。")
    start.keyboard.press("Enter")
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    return start


def _open(page: Page) -> None:
    page.get_by_role("button", name="Answer Assistant").click()
    expect(page.locator(SHEET)).to_be_visible()


def _press(page: Page, name: str) -> None:
    page.locator(SHEET).get_by_role("button", name=name, exact=True).click()


def _describe(page: Page, text: str = WISH) -> None:
    page.fill(DESCRIPTION, text)
    page.keyboard.press("Enter")


def _request(llm) -> dict:
    """The content of the last request for suggestions."""
    kind, messages = llm.calls[-1]
    assert kind == "parse:AnswerSuggestions"
    return json.loads(messages[1]["content"])


def test_chosen_sentence_can_be_changed_before_it_is_sent(talking: Page, llm):
    _open(talking)
    expect(talking.locator(SHEET)).to_contain_text(PARTNER_REPLY)
    expect(talking.locator(DESCRIPTION)).to_be_focused()
    _describe(talking)
    expect(talking.locator(f"{SUGGESTION} [lang=ja]:not(.hint)")).to_have_text(SUGGESTED)
    expect(talking.locator(f"{SHEET} h3")).to_be_focused()
    expect(talking.locator(f"{SHEET} .answer-assistant > [role=status]")).to_have_text("3 suggestions")
    assert _request(llm)["description"] == WISH
    talking.locator(SUGGESTION).nth(1).click()
    expect(talking.locator(SHEET)).to_be_hidden()
    expect(talking.locator(INPUT)).to_have_value(SUGGESTED[1])
    expect(talking.locator(INPUT)).to_be_focused()
    talking.keyboard.type("はい。")
    talking.keyboard.press("Enter")
    expect(talking.locator(".message.user .message-text").last).to_have_text(f"{SUGGESTED[1]}はい。")


def _stored(page: Page) -> list[dict]:
    """The messages of the open session."""
    address, session = page.url.split("#")[0], page.url.rsplit("/", 1)[1]
    return page.request.get(f"{address}api/sessions/{session}").json()["messages"]


def _send(page: Page, text: str, count: int) -> None:
    page.fill(INPUT, text)
    page.keyboard.press("Enter")
    expect(page.locator(".message .message-text")).to_have_count(count)


def test_help_is_stored_with_the_message_that_follows(talking: Page):
    _open(talking)
    _describe(talking)
    talking.locator(SUGGESTION).nth(1).click()
    _open(talking)
    _press(talking, "Give me ideas")  # the sentence that was taken over stays relevant
    expect(talking.locator(f"{SHEET} h3")).to_be_visible()
    talking.keyboard.press("Escape")
    _send(talking, "はい。", 4)
    _send(talking, "どうも。", 6)
    asked = {"kind": "describe", "wish": WISH, "suggestions": SUGGESTED, "chosen": 1}
    assert [message["help"] for message in _stored(talking) if message["role"] == "user"] == [
        None,
        {"asked": asked},
        None,
    ]


def test_help_without_a_choice_is_stored_as_well(talking: Page):
    _open(talking)
    _press(talking, "I did not understand")
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    talking.keyboard.press("Escape")
    _send(talking, "はい。", 4)
    asked = {"kind": "not_understood", "wish": "", "suggestions": SUGGESTED, "chosen": None}
    assert _stored(talking)[2]["help"] == {"asked": asked}


def test_sentence_is_not_sent_automatically(page: Page, app_url, llm):
    page.goto(f"{app_url}/#/conversation")
    page.get_by_label("Send automatically").check()
    _open(page)
    _describe(page)
    page.locator(SUGGESTION).first.click()
    expect(page.locator(INPUT)).to_have_value(SUGGESTED[0])
    expect(page.locator(INPUT)).to_be_focused()
    page.wait_for_timeout(200)
    assert llm.kinds() == ["parse:AnswerSuggestions"]
    page.keyboard.press("Enter")
    expect(page.locator(".message.user .message-text")).to_have_text(SUGGESTED[0])


def test_start_page_creates_no_session_and_offers_no_question_about_the_partner(start: Page, llm):
    _open(start)
    expect(start.locator(SHEET).get_by_role("button", name="I did not understand")).to_have_count(0)
    _press(start, "Give me ideas")
    expect(start.locator(SUGGESTION)).to_have_count(3)
    assert _request(llm) == {"conversation": []}
    expect(start.locator(".session-item")).to_have_count(0)


def test_question_about_the_last_line(talking: Page, llm):
    _open(talking)
    _press(talking, "I did not understand")
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    assert _request(llm)["conversation"][-1] == {"speaker": "partner", "text": PARTNER_REPLY}


def test_line_that_was_not_understood_is_no_topic(talking: Page, llm):
    _send(talking, "One ramen", 4)
    _open(talking)
    expect(talking.locator(f"{SHEET} .partner-line")).to_have_text(PARTNER_REPLY)
    _press(talking, "I did not understand")
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    assert _request(llm)["conversation"][-1]["text"] == PARTNER_REPLY


def test_description_can_be_changed_and_sent_again(talking: Page, llm):
    _open(talking)
    _describe(talking)
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    expect(talking.locator(DESCRIPTION)).to_have_value(WISH)
    llm.responses[AnswerSuggestions] = lambda: answer_suggestions("ビールをください。", "ビールをお願いします。")
    _describe(talking, "One beer")
    expect(talking.locator(SUGGESTION)).to_have_count(2)
    assert _request(llm)["description"] == "One beer"


def test_closing_changes_nothing_and_opening_again_shows_the_suggestions(talking: Page, llm):
    talking.fill(INPUT, "ラーメン")
    _open(talking)
    expect(talking.locator(DESCRIPTION)).to_have_value("ラーメン")  # what was written is the first description
    _describe(talking)
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    _press(talking, "Close")
    expect(talking.locator(SHEET)).to_be_hidden()
    expect(talking.locator(INPUT)).to_have_value("ラーメン")
    _open(talking)
    expect(talking.locator(DESCRIPTION)).to_have_value(WISH)
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    assert llm.kinds().count("parse:AnswerSuggestions") == 1
    talking.keyboard.press("Escape")
    talking.fill(INPUT, "はい。")
    talking.keyboard.press("Enter")
    expect(talking.locator(".message .message-text")).to_have_count(4)
    _open(talking)
    expect(talking.locator(DESCRIPTION)).to_have_value("")  # it is the next turn
    expect(talking.locator(SUGGESTION)).to_have_count(0)


@pytest.mark.parametrize("close", ["Escape", "button", "outside", "share"])
def test_closing_cancels_the_request(talking: Page, llm, hold, close):
    release = hold()
    _open(talking)
    _describe(talking)
    expect(talking.locator(SHEET)).to_contain_text("Looking for sentences...")
    with talking.expect_request("**/cancel"):
        match close:
            case "Escape":
                talking.keyboard.press("Escape")
            case "button":
                _press(talking, "Close")
            case "outside":
                talking.mouse.click(5, 5)
            case "share":
                talking.evaluate("window.jlTeacher.share({ image: null, text: '空車', subject: '' })")
    release.set()
    if close == "share":
        expect(talking.locator(DESCRIPTION)).to_have_value("空車")
        talking.keyboard.press("Escape")
    expect(talking.locator(SHEET)).to_be_hidden()
    expect(talking.locator("#toast")).to_be_hidden()
    _open(talking)
    expect(talking.locator(SUGGESTION)).to_have_count(0)


def test_cancel_button_keeps_the_description(talking: Page, hold):
    hold()
    _open(talking)
    _describe(talking)
    expect(talking.locator(SHEET).get_by_role("button", name="Give me ideas")).to_be_disabled()
    _press(talking, "Cancel")
    expect(talking.locator(f"{SHEET} .loading")).to_have_count(0)
    expect(talking.locator(DESCRIPTION)).to_have_value(WISH)
    expect(talking.locator(DESCRIPTION)).to_be_focused()


def test_description_without_suggestions_is_kept(talking: Page):
    talking.fill(INPUT, "はい")
    _open(talking)
    talking.keyboard.press("Escape")
    talking.fill(INPUT, "ラーメン")
    _open(talking)
    expect(talking.locator(DESCRIPTION)).to_have_value("ラーメン")  # an unchanged draft follows the answer field
    talking.fill(DESCRIPTION, WISH)
    talking.keyboard.press("Escape")
    _open(talking)
    expect(talking.locator(DESCRIPTION)).to_have_value(WISH)


def test_suggestions_are_still_there_after_a_failed_first_message(start: Page, llm):
    _open(start)
    _describe(start)
    start.locator(SUGGESTION).first.click()
    llm.fail.add("ConversationTurn")
    start.keyboard.press("Enter")
    expect(start.locator("#toast")).to_contain_text(UNAVAILABLE)
    expect(start.locator(INPUT)).to_have_value(SUGGESTED[0])
    _open(start)
    expect(start.locator(DESCRIPTION)).to_have_value(WISH)
    expect(start.locator(SUGGESTION)).to_have_count(3)
    start.keyboard.press("Escape")
    llm.fail.clear()
    _send(start, SUGGESTED[0], 2)
    assert _stored(start)[0]["help"]["asked"]["chosen"] == 0


def test_help_of_a_message_that_failed_while_another_page_was_open(talking: Page, llm, hold):
    _open(talking)
    _describe(talking)
    talking.locator(SUGGESTION).first.click()
    release = hold()
    llm.fail.add("ConversationTurn")
    talking.keyboard.press("Enter")
    expect(talking.locator(".typing")).to_be_visible()
    talking.click(".feature-menu >> text=Dictionary")
    expect(talking.locator("[data-start=dictionary]")).to_be_visible()
    release.set()
    expect(talking.locator("#toast")).to_be_visible()
    talking.go_back()
    expect(talking.locator(INPUT)).to_have_value(SUGGESTED[0])
    llm.fail.clear()
    _send(talking, SUGGESTED[0], 4)
    assert _stored(talking)[2]["help"]["asked"]["chosen"] == 0


def test_errors_are_shown_in_the_window(talking: Page, llm):
    _open(talking)
    llm.fail.add("AnswerSuggestions")
    _describe(talking)
    expect(talking.locator(SHEET).get_by_role("alert")).to_contain_text(UNAVAILABLE)
    llm.fail.clear()
    llm.responses[AnswerSuggestions] = lambda: answer_suggestions(understood=False)
    _describe(talking, "asdf")
    expect(talking.locator(SHEET).get_by_role("alert")).to_contain_text("Describe in other words")
    calls = len(llm.calls)
    _describe(talking, "あ" * (MAX_TURN_LENGTH + 1))
    expect(talking.locator("#toast")).to_contain_text("must not be longer")
    _describe(talking, " ")
    assert len(llm.calls) == calls


def test_description_can_be_spoken_and_closing_ends_the_recording(talking: Page, transcriber):
    transcriber.text = "I want to pay"
    _open(talking)
    _press(talking, "Speak")
    expect(talking.locator(f"{SHEET} .voice-status")).to_have_text("Click to stop")
    _press(talking, "Stop recording")
    expect(talking.locator(DESCRIPTION)).to_have_value("I want to pay")
    _press(talking, "Speak")
    expect(talking.locator(f"{SHEET} .voice-status")).to_have_text("Click to stop")
    talking.keyboard.press("Escape")
    expect(talking.locator(SHEET)).to_be_hidden()
    talking.wait_for_timeout(200)
    assert len(transcriber.calls) == 1


def test_only_when_it_is_the_turn_of_the_learner(talking: Page, hold):
    button = talking.get_by_role("button", name="Answer Assistant")
    release = hold()
    talking.fill(INPUT, "はい。")
    talking.keyboard.press("Enter")
    expect(talking.locator(".typing")).to_be_visible()
    expect(button).to_be_disabled()
    release.set()
    expect(button).to_be_enabled()
    talking.get_by_role("button", name="Speak instead").click()
    talking.locator("#conversation-form .voice-button").click()
    expect(talking.locator("#conversation-form .voice-status")).to_have_text("Click to stop")
    expect(button).to_be_disabled()
    talking.locator("#conversation-form .voice-button").click()
    expect(talking.locator(INPUT)).to_have_value(SPOKEN_TEXT)
    expect(button).to_be_enabled()


def test_conversation_that_was_wrapped_up_in_another_window(talking: Page, llm):
    talking.fill(INPUT, "友達と駅に会う。")
    talking.keyboard.press("Enter")
    expect(talking.locator(".message .message-text")).to_have_count(4)
    _open(talking)
    session = talking.url.rsplit("/", 1)[1]
    assert talking.request.post(f"{talking.url.split('#')[0]}api/sessions/{session}/summary").ok
    _describe(talking)
    expect(talking.locator(SHEET)).to_be_hidden()
    expect(talking.locator(".conversation-summary")).to_be_visible()
    expect(talking.locator("#toast")).to_contain_text("wrapped up")
    expect(talking.get_by_role("button", name="Answer Assistant")).to_have_count(0)


def test_suggestions_are_dropped_with_the_conversation(talking: Page):
    _open(talking)
    _describe(talking)
    expect(talking.locator(SUGGESTION)).to_have_count(3)
    talking.go_back()
    expect(talking.locator("[data-start=conversation]")).to_be_visible()
    expect(talking.locator(SHEET)).to_be_hidden()
    _open(talking)
    expect(talking.locator(DESCRIPTION)).to_have_value("")
