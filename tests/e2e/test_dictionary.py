"""Dictionary (dictionary-view.js, text-view.js): description, entries and questions."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.lookup import Lookup, TranslatedLookup, TranslatedWord
from jl_teacher.services.lookup import NOT_FOUND
from tests.fakes import JAPANESE_ANSWER, SPOKEN_TEXT, lookup, lookup_word

pytestmark = pytest.mark.e2e

START = "#dictionary-start textarea"
AREA = "#dictionary-area textarea"
QUERY = "a bar where you can eat"


@pytest.fixture
def start(page: Page, app_url) -> Page:
    page.goto(f"{app_url}/#/dictionary")
    expect(page.locator(START)).to_be_focused()
    return page


@pytest.fixture
def found(start: Page) -> Page:
    """The app with the entries of `lookup()`."""
    start.fill(START, QUERY)
    start.keyboard.press("Enter")
    expect(start.locator(".entry")).to_have_count(2)
    return start


def test_entries_are_shown_with_their_source(found: Page):
    best, other = found.locator(".entry").all()
    expect(best.locator("header")).to_have_text("居酒屋いざかや名詞")
    expect(best.locator(".definitions li")).to_contain_text(["酒場"])
    expect(best.locator(".entry-example")).to_have_text("友達と居酒屋で飲みました。")
    expect(best.locator(".entry-check")).to_have_count(0)
    link = best.get_by_role("link", name="Wiktionary")
    expect(link).to_have_attribute("href", "https://ja.wiktionary.org/wiki/%E3%81%84%E3%81%96%E3%81%8B%E3%82%84")
    expect(best.get_by_role("link", name="CC BY-SA 4.0")).to_be_visible()
    expect(other.locator(".hint")).to_have_text("Definition written by the language model")
    expect(found.locator(".lookup-query")).to_have_text(QUERY)
    expect(found.locator("#session-title")).to_have_text("居酒屋")
    found.reload()
    expect(found.locator(".entry")).to_have_count(2)


def test_further_definitions_appear_after_a_click(start: Page, llm):
    llm.responses[Lookup] = lambda: lookup(lookup_word(term="来る", reading="くる"))
    start.fill(START, "to come")
    start.keyboard.press("Enter")
    expect(start.locator(".definitions li:visible")).to_have_count(3)
    start.locator(".entry summary").click()
    assert start.locator(".definitions li:visible").count() > 3
    expect(start.locator(".entry details ol")).to_have_attribute("start", "4")


@pytest.mark.level("N4")
def test_help_for_the_level(start: Page, llm):
    word = TranslatedWord(
        **lookup_word(term="来る", reading="くる", example="友だちが来ます。").model_dump(),
        explanation="To come towards the speaker.",
        example_translation="A friend is coming.",
    )
    llm.responses[TranslatedLookup] = lambda: TranslatedLookup(is_understood=True, entries=[word])
    start.fill(START, "to come")
    start.keyboard.press("Enter")
    expect(start.locator(".entry")).to_contain_text("To come towards the speaker.")
    expect(start.locator(".definitions li:visible")).to_have_count(2)
    expect(start.get_by_text("A friend is coming.")).to_be_hidden()
    start.locator(".entry summary", has_text="Translation").click()
    expect(start.get_by_text("A friend is coming.")).to_be_visible()


@pytest.mark.parametrize("fail", [False, True])
def test_word_that_was_not_confirmed(start: Page, dictionary, fail):
    dictionary.words = {}
    dictionary.fail = fail
    start.fill(START, QUERY)
    start.keyboard.press("Enter")
    text = "Not checked, the dictionary is not reachable" if fail else "Not confirmed by the dictionary"
    expect(start.locator(".entry-check")).to_have_text([text, text])


def test_rejected_description_can_be_changed(start: Page, llm):
    llm.responses[Lookup] = lambda: Lookup(is_understood=False, entries=[])
    start.fill(START, "asdf")
    start.keyboard.press("Enter")
    expect(start.get_by_role("alert").first).to_have_text(str(NOT_FOUND))
    expect(start.locator(AREA)).to_have_value("asdf")
    expect(start.locator("#chat")).to_be_hidden()
    llm.responses[Lookup] = lookup
    start.keyboard.press("Enter")
    expect(start.locator(".entry")).to_have_count(2)
    expect(start.locator("#chat")).to_be_visible()


def test_search_can_be_cancelled(start: Page, hold):
    hold()
    start.fill(START, QUERY)
    start.keyboard.press("Enter")
    start.locator(".loading").get_by_role("button", name="Cancel").click()
    expect(start.locator(AREA)).to_have_value(QUERY)


def test_description_by_voice(start: Page):
    start.locator("#dictionary-start .record-button").click()
    expect(start.locator("#dictionary-start .voice-status")).to_have_text("Click to stop")
    start.locator("#dictionary-start .voice-button").click()
    expect(start.locator(START)).to_have_value(SPOKEN_TEXT)


def test_question_and_answer(found: Page, llm):
    llm.stream_text = JAPANESE_ANSWER
    expect(found.locator("#chat-attach")).to_be_hidden()
    found.fill("#chat-input", "What is the difference?")
    found.keyboard.press("Enter")
    expect(found.locator(".message.assistant")).to_have_text(JAPANESE_ANSWER)


def test_reject_a_word_and_take_it_back(found: Page):
    headings = found.locator(".lookup :is(h2, h3)")
    expect(headings).to_have_text(["居酒屋", "Other words", "推し活"])
    found.locator(".entry").first.get_by_role("button", name="This is not the right word").click()
    expect(headings).to_have_text(["推し活", "Other words", "居酒屋"])
    expect(found.locator("#session-title")).to_have_text("推し活")
    expect(found.locator(".entry.rejected")).to_contain_text("Marked as wrong")
    undo = found.get_by_role("button", name="Undo")
    expect(undo).to_be_focused()
    undo.click()
    expect(headings).to_have_text(["居酒屋", "Other words", "推し活"])
