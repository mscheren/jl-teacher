"""Session list (sidebar.js, main.js): create, rename, delete, order, keyboard."""

import pytest
from playwright.sync_api import Dialog, Page, expect

from jl_teacher.repository import sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.titles import PLACEHOLDER_NAMES

pytestmark = pytest.mark.e2e

DEFAULT_NAME = str(PLACEHOLDER_NAMES[Kind.KANJI])


def test_new_session(page: Page, kanji_url):
    page.goto(kanji_url)
    expect(page.locator("#session-list")).to_have_text("No analyses yet.")
    page.click("#new-session")
    expect(page.locator("#session-title")).to_have_text(DEFAULT_NAME)
    expect(page.locator(".session-item.active .name")).to_have_text(DEFAULT_NAME)


def test_rename_in_header_and_sidebar(page: Page, kanji_url):
    page.goto(kanji_url)
    page.click("#new-session")
    page.click("#rename-session")
    page.get_by_role("textbox", name="Name").fill("Station signs")
    page.keyboard.press("Enter")
    expect(page.locator("#session-title")).to_have_text("Station signs")
    item = page.locator(".session-item")
    item.hover()
    item.get_by_role("button", name="Rename Station signs").click()
    page.get_by_role("textbox", name="Name").fill("Menus")
    page.keyboard.press("Enter")
    expect(item.locator(".name")).to_have_text("Menus")
    expect(page.locator("#session-title")).to_have_text("Menus")


def test_delete_after_confirmation(page: Page, kanji_url):
    page.goto(kanji_url)
    page.click("#new-session")
    messages = []

    def accept(dialog: Dialog) -> None:
        messages.append(dialog.message)
        dialog.accept()

    page.once("dialog", accept)
    item = page.locator(".session-item")
    item.hover()
    item.get_by_role("button", name=f"Delete {DEFAULT_NAME}").click()
    expect(item).to_have_count(0)
    expect(page.locator("[data-start=kanji]")).to_be_visible()
    assert messages == [f'Delete the analysis "{DEFAULT_NAME}" with its image and chat?']


@pytest.fixture
def three_sessions(conn) -> dict[str, int]:
    """Kanji sessions "new", "middle" and "old" in the order of the list."""
    ids = {}
    for day, name in enumerate(["old", "middle", "new"], start=1):
        ids[name] = sessions.create_session(conn, Kind.KANJI)
        conn.execute(
            "UPDATE sessions SET name = ?, name_source = 'user', updated_at = ? WHERE id = ?",
            (name, f"2026-01-0{day} 12:00:00", ids[name]),
        )
    conn.commit()
    return ids


def _ask(page: Page, text: str) -> None:
    page.fill("#chat-input", text)
    page.keyboard.press("Enter")


def test_changed_session_moves_to_the_top(page: Page, kanji_url, three_sessions, hold):
    page.goto(kanji_url)
    names = page.locator(".session-item .name")
    expect(names).to_have_text(["new", "middle", "old"])
    names.get_by_text("old").click()
    expect(page.locator("#session-title")).to_have_text("old")
    expect(names).to_have_text(["new", "middle", "old"])  # opening is not a change
    release = hold()
    _ask(page, "What does this mean?")
    expect(names).to_have_text(["old", "new", "middle"])  # before the answer is complete
    release.set()
    expect(page.locator("#chat-cancel")).to_be_hidden()
    page.reload()
    expect(names).to_have_text(["old", "new", "middle"])


def test_message_if_the_list_cannot_be_loaded(page: Page, kanji_url, three_sessions):
    page.route("**/api/sessions?kind=kanji", lambda route: route.fulfill(status=500, json={"error": "Broken."}))
    page.goto(kanji_url)
    expect(page.locator("#session-list")).to_have_text("The list could not be loaded.")
    page.click("#new-session")
    expect(page.locator(".session-item")).to_have_count(1)
    expect(page.locator("#session-list .hint")).to_have_text("The list could not be loaded.")
    page.unroute("**/api/sessions?kind=kanji")
    page.goto(f"{kanji_url}/{three_sessions['old']}")  # the next address loads the list again
    expect(page.locator(".session-item")).to_have_count(4)
    expect(page.locator("#session-list .hint")).to_have_count(0)


def test_enter_and_escape_of_an_ime_do_not_end_the_renaming(page: Page, kanji_url):
    page.goto(kanji_url)
    page.click("#new-session")
    page.click("#rename-session")
    field = page.get_by_role("textbox", name="Name")
    field.fill("駅")
    for key in ("Enter", "Escape"):
        field.dispatch_event("keydown", {"key": key, "isComposing": True})
        expect(field).to_have_value("駅")
    field.press("Enter")
    expect(page.locator("#session-title")).to_have_text("駅")
    expect(field).to_have_count(0)
    expect(page.locator("#rename-session")).to_be_focused()


def test_rename_and_delete_by_keyboard(page: Page, kanji_url, three_sessions):
    page.goto(kanji_url)
    page.locator(".session-item", has_text="middle").focus()
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Rename middle", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("textbox", name="Name")).to_have_value("middle")
    page.keyboard.type("signs")
    page.keyboard.press("Enter")
    expect(page.locator(".session-item .name")).to_have_text(["signs", "new", "old"])
    expect(page.get_by_role("button", name="Rename signs", exact=True)).to_be_focused()
    assert page.url == kanji_url  # the session was not opened
    page.once("dialog", lambda dialog: dialog.accept())
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.locator(".session-item .name")).to_have_text(["new", "old"])
    page.locator(".session-item", has_text="old").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#session-title")).to_have_text("old")


def test_renaming_continues_when_an_answer_arrives(page: Page, kanji_url, three_sessions, hold):
    page.goto(f"{kanji_url}/{three_sessions['old']}")
    release = hold()
    _ask(page, "What does this mean?")
    names = page.locator(".session-item .name")
    expect(names).to_have_text(["old", "new", "middle"])
    item = page.locator(".session-item", has_text="middle")
    item.hover()
    item.get_by_role("button", name="Rename middle").click()
    field = page.get_by_role("textbox", name="Name")
    field.fill("sig")
    release.set()
    expect(page.locator("#chat-cancel")).to_be_hidden()
    expect(field).to_be_focused()
    page.keyboard.type("ns")
    page.keyboard.press("Enter")
    expect(names).to_have_text(["signs", "old", "new"])


def test_list_is_up_to_date_after_a_cancelled_renaming(page: Page, kanji_url, three_sessions):
    page.goto(f"{kanji_url}/{three_sessions['old']}")
    names = page.locator(".session-item .name")
    page.fill("#chat-input", "What does this mean?")
    item = page.locator(".session-item", has_text="middle")
    item.hover()
    item.get_by_role("button", name="Rename middle").click()
    page.evaluate("document.querySelector('#chat-form').requestSubmit()")  # the renaming keeps the focus
    expect(page.locator("#chat-messages .message.assistant")).to_be_visible()
    expect(page.locator("#chat-cancel")).to_be_hidden()
    page.get_by_role("textbox", name="Name").press("Escape")
    expect(names).to_have_text(["old", "new", "middle"])
