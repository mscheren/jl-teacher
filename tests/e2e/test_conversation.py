"""Conversation Partner with text input (conversation-view.js, player.js, voices.js): voice choice, chat, playback."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.conversation import TranslatedTurn
from jl_teacher.repository.messages import NOT_UNDERSTOOD
from jl_teacher.speech.synthesis import VOICES
from jl_teacher.web.speech import SAMPLE_TEXT
from tests.fakes import PARTNER_REPLY, conversation_turn

pytestmark = pytest.mark.e2e

INPUT = "#conversation-text"
ORDER = "注文お願いします。"
NANAMI, KEITA = (voice.id for voice in VOICES)


@pytest.fixture
def start(always_played, page: Page, app_url) -> Page:
    """The start page with text input."""
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    expect(page.locator(INPUT)).to_be_focused()
    return page


def _say(page: Page, text: str = ORDER) -> None:
    page.fill(INPUT, text)
    page.keyboard.press("Enter")


@pytest.fixture
def talking(start: Page) -> Page:
    """The app with one answered message. The answer is playing."""
    _say(start)
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    return start


@pytest.fixture
def held_answer(hold):
    """Holds the partner's answer back until the event is set."""
    return hold()


def test_first_message_opens_a_conversation_and_the_answer_is_played(talking: Page, synthesizer):
    expect(talking.locator(".message.user .message-text")).to_have_text(ORDER)
    expect(talking.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    expect(talking.locator("#session-title")).to_have_text("ラーメン屋で食事する")
    expect(talking.locator("#conversation-role")).to_have_text("Partner: 店員")
    expect(talking.locator(".session-item")).to_have_count(1)
    expect(talking.locator(INPUT)).to_be_focused()
    expect(talking.locator(INPUT)).to_have_value("")
    expect(talking.locator("#chat")).to_be_hidden()
    assert talking.url.endswith("#/conversation/1")
    assert synthesizer.calls == [(PARTNER_REPLY, NANAMI)]


def test_conversation_continues_and_survives_a_reload(talking: Page, llm):
    _say(talking, "ラーメンをください。")
    expect(talking.locator(".message .message-text")).to_have_count(4)
    talking.reload()
    expect(talking.locator(".message .message-text")).to_have_count(4)
    expect(talking.locator(".message[data-state]")).to_have_count(0)
    assert len(llm.calls) == 2


def test_messages_of_both_sides_can_be_replayed_and_stopped(talking: Page, synthesizer):
    user, assistant = talking.locator(".message.user"), talking.locator(".message.assistant")
    user.get_by_role("button", name="Play").click()
    expect(user).to_have_attribute("data-state", "playing")
    expect(assistant).not_to_have_attribute("data-state", "playing")
    assert synthesizer.calls[-1] == (ORDER, KEITA)  # the learner speaks with the other voice
    user.get_by_role("button", name="Play").click()
    expect(talking.locator("[data-state]")).to_have_count(0)
    assistant.get_by_role("button", name="Play").click()
    expect(assistant).to_have_attribute("data-state", "playing")
    assert synthesizer.calls.count((PARTNER_REPLY, NANAMI)) == 1  # replayed from the browser cache


def test_state_is_removed_when_the_audio_has_ended(start: Page, synthesizer):
    synthesizer.seconds = 0.2
    _say(start)
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    expect(start.locator("[data-state]")).to_have_count(0)
    assert len(synthesizer.calls) == 1


def test_leaving_the_conversation_stops_the_audio(talking: Page):
    talking.locator(".feature-item", has_text="Conversation Partner").click()
    expect(talking.locator("[data-start=conversation]")).to_be_visible()
    expect(talking.locator("[data-start=conversation]").locator(INPUT)).to_be_focused()
    talking.locator(".session-item").click()
    expect(talking.locator(".message.assistant")).to_be_visible()
    expect(talking.locator("[data-state]")).to_have_count(0)


def test_voice_is_chosen_on_the_start_page_and_kept(start: Page, synthesizer):
    expect(start.get_by_role("radio", name="Nanami")).to_be_checked()
    start.get_by_role("radio", name="Keita").check()
    start.reload()
    expect(start.get_by_role("radio", name="Keita")).to_be_checked()
    _say(start)
    expect(start.locator("#voice-select")).to_have_value(KEITA)
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    assert synthesizer.calls == [(PARTNER_REPLY, KEITA)]


def test_voice_can_be_changed_in_the_conversation(talking: Page, synthesizer):
    talking.locator("#voice-select").select_option(KEITA)
    for role, call in (("assistant", (PARTNER_REPLY, KEITA)), ("user", (ORDER, NANAMI))):
        message = talking.locator(f".message.{role}")
        if message.get_attribute("data-state"):
            message.get_by_role("button", name="Play").click()  # stops the answer that is playing
        message.get_by_role("button", name="Play").click()
        expect(message).to_have_attribute("data-state", "playing")
        assert synthesizer.calls[-1] == call


def test_voice_samples(start: Page, synthesizer):
    sample = start.get_by_role("button", name="Play a sample of Keita")
    sample.click()
    expect(sample).to_have_attribute("data-state", "playing")
    expect(start.get_by_role("radio", name="Nanami")).to_be_checked()
    sample.click()
    expect(sample).to_have_attribute("aria-pressed", "false")
    assert synthesizer.calls == [(SAMPLE_TEXT, KEITA)]


def test_other_language_is_not_understood(start: Page, llm):
    _say(start, "Can you speak English?")
    expect(start.locator(".message.assistant")).to_have_text(NOT_UNDERSTOOD)
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")
    expect(start.locator("#conversation-role")).to_have_text("")
    assert llm.calls == []


def test_failed_audio_does_not_break_the_conversation(start: Page, synthesizer):
    synthesizer.fail = True
    _say(start)
    expect(start.locator("#toast")).to_contain_text("The speech service is currently unavailable.")
    expect(start.locator(".message.assistant")).to_have_text(PARTNER_REPLY)
    expect(start.locator("[data-state]")).to_have_count(0)
    synthesizer.fail = False
    start.locator(".message.assistant").get_by_role("button", name="Play").click()
    expect(start.locator(".message.assistant")).to_have_attribute("data-state", "playing")


def test_failed_answer_returns_the_text(start: Page, llm):
    llm.fail.add("ConversationTurn")
    _say(start)
    expect(start.locator("#toast")).to_contain_text("The Gemini API is currently unavailable.")
    expect(start.locator(INPUT)).to_have_value(ORDER)
    expect(start.locator(".message")).to_have_count(0)
    llm.fail.clear()
    start.locator("#conversation-send").click()
    expect(start.locator(".message.assistant")).to_have_text(PARTNER_REPLY)
    expect(start.locator(".session-item")).to_have_count(1)


def test_waiting_for_the_answer(start: Page, llm, held_answer):
    _say(start)
    expect(start.locator(".message.user")).to_have_text(ORDER)
    expect(start.locator(".typing")).to_be_visible()
    expect(start.locator("#conversation-send")).to_be_hidden()
    _say(start, "ラーメンをください。")  # not sent before the answer
    expect(start.locator(".message.user")).to_have_count(1)
    held_answer.set()
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    expect(start.locator(".typing")).to_have_count(0)
    expect(start.locator(INPUT)).to_have_value("ラーメンをください。")
    assert len(llm.calls) == 1


def test_answer_for_a_conversation_in_the_background_is_not_played(start: Page, synthesizer, held_answer):
    _say(start)
    expect(start.locator(".typing")).to_be_visible()
    start.locator("#new-session").click()
    expect(start.locator(".session-item")).to_have_count(2)
    expect(start.locator(".typing")).to_have_count(0)
    held_answer.set()
    first = start.locator(".session-item", has_text="ラーメン屋で食事する")
    expect(first).to_be_visible()
    expect(start.locator(".message")).to_have_count(0)
    assert synthesizer.calls == []
    first.click()
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)


def test_answer_does_not_interrupt_a_rename(start: Page, held_answer):
    _say(start)
    expect(start.locator(".typing")).to_be_visible()
    start.locator("#rename-session").click()
    name = start.get_by_role("textbox", name="Name")
    name.fill("練習")
    held_answer.set()
    expect(start.locator(".message.assistant .message-text")).to_have_text(PARTNER_REPLY)
    expect(name).to_be_focused()
    name.press("Enter")
    expect(start.locator("#session-title")).to_have_text("練習")


def test_empty_message_is_not_sent(start: Page, llm):
    start.keyboard.press("Enter")
    start.keyboard.press("Shift+Enter")
    expect(start.locator(INPUT)).to_have_value("\n")
    expect(start.locator(".session-item")).to_have_count(0)
    assert llm.calls == []


@pytest.mark.level("N4")
def test_keywords_are_no_buttons(start: Page, llm):
    llm.responses[TranslatedTurn] = lambda: TranslatedTurn(
        **conversation_turn(reply="おちゃですか。").model_dump(), replies=["おちゃ"], how_to_say="", translation="Tea?"
    )
    _say(start, "こんにちは。")
    expect(start.locator(".message-help li")).to_have_count(1)
    expect(start.locator(".message-help .suggestion")).to_have_count(0)


@pytest.mark.level("N5")
def test_help_for_beginners(start: Page, llm):
    llm.responses[TranslatedTurn] = lambda: TranslatedTurn(
        **conversation_turn(reply="おちゃですか。").model_dump(),
        replies=["はい、おちゃです。"],
        how_to_say="",
        translation="Is it tea?",
    )
    _say(start, "こんにちは。")
    expect(start.locator(".message-help p")).to_have_text("Is it tea?")
    replies = start.locator(".message-help .suggestion")
    expect(replies).to_have_text(["はい、おちゃです。"])
    replies.click()
    expect(start.locator(INPUT)).to_have_value("はい、おちゃです。")
    expect(start.locator(".message")).to_have_count(2)  # not sent
    _say(start, "はい。")
    expect(start.locator(".message-help p")).to_have_count(2)
    expect(start.locator(".message-help li")).to_have_count(1)  # only for the last message


def _speak(page: Page) -> None:
    for name in ("Speak", "Stop recording"):
        page.get_by_role("button", name=name, exact=True).click()
    expect(page.locator(INPUT)).not_to_have_value("")


@pytest.mark.parametrize(
    ("choice", "after_typed", "after_spoken"),
    [(None, False, True), ("Always", True, True), ("Only with the play button", False, False)],
)
def test_choice_of_playback(page: Page, app_url, synthesizer, choice, after_typed, after_spoken):
    page.goto(f"{app_url}/#/conversation")
    if choice:
        page.locator("[data-start=conversation]").get_by_label("Play answers").select_option(choice)
    _speak(page)
    page.keyboard.press("Enter")
    answers = page.locator(".message.assistant .message-text")
    expect(answers).to_have_count(1)
    page.reload()
    expect(answers).to_have_count(1)
    expect(page.locator("#conversation").get_by_label("Play answers").locator("option:checked")).to_have_text(
        choice or "After spoken messages"
    )
    page.get_by_role("button", name="Type instead").click()
    _say(page)
    expect(answers).to_have_count(2)
    page.wait_for_timeout(200)
    assert len(synthesizer.calls) == after_typed + after_spoken
    if not after_typed:
        page.locator(".message.assistant").last.get_by_role("button", name="Play").click()
    expect(page.locator(".message.assistant").last).to_have_attribute("data-state", "playing")


@pytest.mark.parametrize("is_left", [False, True])
def test_spoken_text_that_is_sent_again_is_played(page: Page, app_url, llm, hold, is_left):
    page.goto(f"{app_url}/#/conversation")
    llm.fail = {"ConversationTurn"}
    release = hold()
    _speak(page)
    with page.expect_response("**/turns"):
        page.keyboard.press("Enter")
        expect(page.locator("#conversation-messages .typing")).to_be_visible()
        if is_left:
            page.evaluate("location.hash = '#/correction'")
            expect(page.locator("#conversation")).to_be_hidden()
        release.set()
    if is_left:
        page.go_back()
    expect(page.locator("#toast")).to_be_visible()
    expect(page.locator(INPUT)).not_to_have_value("")
    llm.fail = set()
    page.locator("#conversation-send").click()
    expect(page.locator(".message.assistant")).to_have_attribute("data-state", "playing")


def test_mark_a_message_as_misheard(talking: Page):
    message, button = talking.locator(".message.user"), talking.get_by_role("button", name="Recognized wrongly")
    expect(button).to_have_count(1)  # not for the partner
    button.click()
    expect(message).to_contain_text("is not evaluated")
    expect(button).to_be_focused()
    talking.reload()
    expect(button).to_have_attribute("aria-pressed", "true")
    button.click()
    expect(message.locator(".message-text")).to_have_text(ORDER)


def test_mark_keeps_the_place(talking: Page):
    for count in range(2, 7):
        _say(talking, f"{ORDER}{count}")
        expect(talking.locator(".message.assistant:not(.typing)")).to_have_count(count)
    talking.locator(".message.user").first.scroll_into_view_if_needed()
    button = talking.get_by_role("button", name="Recognized wrongly").first
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    expect(button).to_be_focused()
    expect(button).to_be_in_viewport()
