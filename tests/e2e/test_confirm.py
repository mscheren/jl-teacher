"""Questions that the user has to confirm (confirm.js), with the deletion of a session as the example"""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.repository import sessions
from jl_teacher.repository.sessions import Kind

pytestmark = pytest.mark.e2e

DIALOG = "#confirm"
SHOW_ERROR = """async () => {
  const { showError } = await import(document.querySelector("script[type=module][src*='main.js']").src
    .replace("main.js", "dom.js"));
  showError("Error");
}"""
ASK_TWICE = """async () => {
  const { askConfirm } = await import(document.querySelector("script[type=module][src*='main.js']").src
    .replace("main.js", "confirm.js"));
  window.answers = [];
  askConfirm("First?", "Yes").then((answer) => {
    window.answers.push(answer);
    return askConfirm("Second?", "Yes");
  }).then((answer) => window.answers.push(answer));
}"""


@pytest.fixture
def asked(page: Page, kanji_url, conn) -> Page:
    """The list of one session with the open question whether to delete it."""
    sessions.create_session(conn, Kind.KANJI)
    conn.commit()
    page.goto(kanji_url)
    page.locator(".session-item").hover()
    page.locator(".session-item").get_by_role("button", name="Delete").click()
    expect(page.locator(DIALOG)).to_be_visible()
    return page


def _expect_declined(page: Page, client) -> None:
    expect(page.locator(DIALOG)).to_be_hidden()
    page.wait_for_timeout(200)
    assert len(client.get("/api/sessions?kind=kanji").get_json()["sessions"]) == 1


def test_labels(asked: Page):
    dialog = asked.get_by_role("alertdialog")
    expect(dialog).to_have_accessible_name(asked.locator("#confirm-question").inner_text())
    expect(dialog.get_by_role("button")).to_have_text(["Cancel", "Delete"])
    expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()


def test_escape_declines(asked: Page, client):
    asked.keyboard.press("Escape")
    _expect_declined(asked, client)
    expect(asked.locator(".session-item").get_by_role("button", name="Delete")).to_be_focused()


def test_click_outside_declines(asked: Page, client):
    asked.mouse.click(5, 5)
    _expect_declined(asked, client)


def test_back_button_declines(asked: Page, client):
    address = asked.url
    assert asked.evaluate("window.jlTeacher.back()")
    _expect_declined(asked, client)
    assert asked.url == address


def test_other_address_declines(asked: Page, client):
    asked.evaluate("location.hash = '#/settings'")
    _expect_declined(asked, client)
    expect(asked.locator("#settings-area form").first).to_be_visible()


def test_shared_content_declines(asked: Page, client):
    asked.evaluate("window.jlTeacher.share({ image: null, text: '空車', subject: '' })")
    _expect_declined(asked, client)
    expect(asked.locator("#sheet textarea")).to_have_value("空車")


def test_error_stays_visible_after_the_answer(asked: Page):
    asked.evaluate(SHOW_ERROR)
    expect(asked.locator(f"{DIALOG} #toast")).to_be_visible()
    asked.locator("#confirm-cancel").click()
    expect(asked.locator(DIALOG)).to_be_hidden()
    expect(asked.locator("#toast")).to_be_visible()


def test_double_click_answers_one_question(page: Page, app_url):
    page.goto(app_url)
    page.evaluate(ASK_TWICE)
    page.locator("#confirm-accept").dblclick()
    expect(page.locator("#confirm-question")).to_have_text("Second?")
    expect(page.locator(DIALOG)).to_be_visible()
    assert page.evaluate("window.answers") == [True]
    page.locator("#confirm-cancel").click()
    expect(page.locator(DIALOG)).to_be_hidden()
    assert page.evaluate("window.answers") == [True, False]


def test_long_question_fits_on_a_small_phone(page: Page, app_url):
    page.set_viewport_size({"width": 320, "height": 360})
    page.goto(app_url)
    page.evaluate(ASK_TWICE)
    page.locator("#confirm-question").evaluate("node => { node.textContent = 'Long question\\n\\n'.repeat(20); }")
    box = page.locator(DIALOG).bounding_box()
    assert box is not None and box["y"] >= 0 and box["y"] + box["height"] <= 360
    assert page.locator(DIALOG).evaluate("node => node.scrollWidth <= node.clientWidth")
    page.locator("#confirm-accept").scroll_into_view_if_needed()
    expect(page.locator("#confirm-accept")).to_be_in_viewport()
