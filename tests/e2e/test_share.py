"""Content that other apps share with the Android app (share-sheet.js). The test takes the role of SharedContent.kt."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.services.impressions import MAX_TEXT_LENGTH
from tests.conftest import FIXTURES

pytestmark = pytest.mark.e2e

SHEET = "#sheet"
IMAGE = "/shared/image"
IS_TOAST_ON_TOP = """() => {
  const toast = document.getElementById("toast");
  const { left, top, width, height } = toast.getBoundingClientRect();
  return document.elementFromPoint(left + width / 2, top + height / 2) === toast;
}"""


@pytest.fixture
def opened(page: Page, app_url) -> Page:
    page.goto(app_url)
    expect(page.locator("#start-page")).to_be_visible()
    return page


def _share(page: Page, image: str | None = None, text: str = "", subject: str = "") -> None:
    assert page.evaluate(
        "(content) => window.jlTeacher.share(content)", {"image": image, "text": text, "subject": subject}
    )


def _impressions(client) -> list:
    return client.get("/api/impressions").get_json()["impressions"]


def test_image(opened: Page, client):
    opened.route(f"**{IMAGE}", lambda route: route.fulfill(path=FIXTURES / "poster.png", content_type="image/png"))
    _share(opened, IMAGE)
    expect(opened.get_by_alt_text("Shared image")).to_be_visible()
    assert _impressions(client) == []
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    opened.locator(SHEET).get_by_role("link", name="Add a note").click()
    expect(opened.locator(SHEET)).to_be_hidden()
    expect(opened.locator("#impression-title")).to_have_text("夏祭りのポスター")


@pytest.mark.parametrize(
    ("text", "subject", "expected"),
    [
        ("空車", "", "空車"),
        ("“お先に\n失礼します”\n https://example.org/#:~:text=x", "Page", "お先に\n失礼します"),
        ("https://example.org/", "記事の題名", "記事の題名"),
        ("https://example.org/", "", "https://example.org/"),
        ("", "記事の題名", "記事の題名"),
        ("詳しくはhttps://example.org/をご覧ください", "", "詳しくはhttps://example.org/をご覧ください"),
        ('"はい" と "いいえ"', "", '"はい" と "いいえ"'),
    ],
)
def test_text(opened: Page, client, text, subject, expected):
    _share(opened, text=text, subject=subject)
    expect(opened.locator(SHEET).get_by_role("button", name="Add")).to_be_focused()
    expect(opened.locator(f"{SHEET} textarea")).to_have_value(expected)
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    expect(opened.locator(SHEET)).to_contain_text("Added to your learning focus.")
    assert [item["impression"]["text"] for item in _impressions(client)] == [expected]


def test_cancel(opened: Page, client):
    _share(opened, text="空車")
    opened.locator(SHEET).get_by_role("button", name="Cancel").click()
    expect(opened.locator(SHEET)).to_be_hidden()
    _share(opened, text="空車")
    assert opened.evaluate("window.jlTeacher.back()")
    expect(opened.locator(SHEET)).to_be_hidden()
    assert _impressions(client) == []


def test_text_that_is_too_long_can_be_shortened(opened: Page):
    _share(opened, text="あ" * (MAX_TEXT_LENGTH + 1))
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    expect(opened.locator("#toast")).to_contain_text(f"must not be longer than {MAX_TEXT_LENGTH} characters")
    assert opened.evaluate(IS_TOAST_ON_TOP)
    opened.locator(f"{SHEET} textarea").fill("短い")
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    expect(opened.locator(SHEET)).to_contain_text("Added to your learning focus.")


def test_error_stays_visible_after_the_sheet_was_closed(opened: Page):
    _share(opened, text="あ" * (MAX_TEXT_LENGTH + 1))
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    opened.keyboard.press("Escape")
    expect(opened.locator(SHEET)).to_be_hidden()
    expect(opened.locator("#toast")).to_be_visible()


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ({"status": 404}, "Request failed (404)."),
        ({"content_type": "image/heic", "body": b"x"}, "Please use a PNG, JPEG or WebP image."),
    ],
)
def test_image_that_cannot_be_used(opened: Page, answer, message):
    opened.route(f"**{IMAGE}", lambda route: route.fulfill(**answer))
    _share(opened, IMAGE)
    expect(opened.locator("#toast")).to_have_text(message)
    expect(opened.locator(SHEET)).to_be_hidden()


def test_nothing_usable(opened: Page):
    _share(opened)
    expect(opened.locator("#toast")).to_have_text("This content cannot be added.")


def test_second_text_while_the_first_is_stored(opened: Page, client):
    routes: list = []
    opened.route("**/api/impressions", routes.append, times=1)
    _share(opened, text="空車")
    with opened.expect_request("**/api/impressions"):
        opened.locator(SHEET).get_by_role("button", name="Add").click()
    expect(opened.locator(SHEET).get_by_role("button", name="Cancel")).to_be_disabled()
    _share(opened, text="満車")
    with opened.expect_response("**/api/impressions"):
        routes[0].continue_()
    opened.wait_for_timeout(200)
    expect(opened.locator(f"{SHEET} textarea")).to_have_value("満車")
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    expect(opened.locator(SHEET)).to_contain_text("Added to your learning focus.")
    assert [item["impression"]["text"] for item in _impressions(client)] == ["満車", "空車"]


def test_text_replaces_an_image_that_is_loading(opened: Page):
    routes: list = []
    opened.route(f"**{IMAGE}", routes.append)
    with opened.expect_request(f"**{IMAGE}"):
        _share(opened, IMAGE)
    expect(opened.locator(SHEET)).to_contain_text("Loading the image...")
    _share(opened, text="空車")
    routes[0].fulfill(status=404)
    opened.wait_for_timeout(200)
    expect(opened.locator(f"{SHEET} textarea")).to_have_value("空車")
    expect(opened.locator("#toast")).to_be_hidden()


def test_input_of_the_open_page_stays(opened: Page):
    opened.locator(".feature-item", has_text="Text Correction").click()
    text = opened.locator("#correction-start textarea")
    text.fill("まだ書いています")
    _share(opened, text="空車")
    opened.locator(SHEET).get_by_role("button", name="Add").click()
    opened.locator(SHEET).get_by_role("button", name="Close").last.click()
    expect(text).to_have_value("まだ書いています")
