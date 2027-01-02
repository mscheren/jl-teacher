"""Content that other apps share with the Android app (share-sheet.js). The test takes the role of SharedContent.kt."""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.services.impressions import MAX_TEXT_LENGTH
from tests.conftest import FIXTURES
from tests.e2e.conftest import answer_question
from tests.fakes import LEARNER_TEXT

pytestmark = pytest.mark.e2e

SHEET = "#sheet"
IMAGE = "/shared/image"
KEEP = "Keep as impression"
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
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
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
    expect(opened.locator(SHEET).get_by_role("button", name="Correct")).to_be_focused()  # no keyboard on a phone
    expect(opened.locator(f"{SHEET} textarea")).to_have_value(expected)
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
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
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
    expect(opened.locator("#toast")).to_contain_text(f"must not be longer than {MAX_TEXT_LENGTH} characters")
    assert opened.evaluate(IS_TOAST_ON_TOP)
    opened.locator(f"{SHEET} textarea").fill("短い")
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
    expect(opened.locator(SHEET)).to_contain_text("Added to your learning focus.")


def test_error_stays_visible_after_the_sheet_was_closed(opened: Page):
    _share(opened, text="あ" * (MAX_TEXT_LENGTH + 1))
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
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
        opened.locator(SHEET).get_by_role("button", name=KEEP).click()
    expect(opened.locator(SHEET).get_by_role("button", name="Cancel")).to_be_disabled()
    _share(opened, text="満車")
    with opened.expect_response("**/api/impressions"):
        routes[0].continue_()
    opened.wait_for_timeout(200)
    expect(opened.locator(f"{SHEET} textarea")).to_have_value("満車")
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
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
    opened.locator(SHEET).get_by_role("button", name=KEEP).click()
    opened.locator(SHEET).get_by_role("button", name="Close").last.click()
    expect(text).to_have_value("まだ書いています")


@pytest.mark.parametrize("address", ["", "#/settings", "#/correction", "#/dictionary"])
@pytest.mark.parametrize(("choice", "name"), [("Correct", "correction"), ("Look up", "dictionary")])
def test_text_for_a_function(opened: Page, app_url, client, choice, name, address):
    opened.goto(f"{app_url}/{address}")
    expect(opened.locator("main :is(textarea, form):visible").first).to_be_visible()
    _share(opened, text="空車")
    opened.locator(SHEET).get_by_role("button", name=choice).click()
    expect(opened.locator(SHEET)).to_be_hidden()
    expect(opened.locator(f"#{name}-start textarea")).to_have_value("空車")
    expect(opened.locator(f"#{name}-start textarea")).to_be_focused()
    assert opened.url.endswith(f"#/{name}")
    assert client.get(f"/api/sessions?kind={name}").get_json()["sessions"] == []
    opened.keyboard.press("Enter")
    expect(opened.locator(".session-item")).to_have_count(1)
    opened.locator("#new-session").click()
    expect(opened.locator(f"#{name}-area textarea")).to_have_value("")


@pytest.mark.parametrize("is_replaced", [True, False])
def test_unsent_text_is_only_replaced_after_a_question(opened: Page, is_replaced):
    opened.locator(".feature-item", has_text="Text Correction").click()
    text = opened.locator("#correction-start textarea")
    text.fill("まだ書いています")
    opened.get_by_role("link", name="Settings").click()
    expect(text).to_be_hidden()
    _share(opened, text="空車")
    opened.locator(SHEET).get_by_role("button", name="Correct").click()
    answer_question(opened, is_replaced)
    if is_replaced:
        expect(text).to_have_value("空車")
        return
    expect(opened.locator(f"{SHEET} textarea")).to_have_value("空車")  # another choice is still possible
    opened.locator(SHEET).get_by_role("button", name="Cancel").click()
    opened.locator(".feature-item", has_text="Text Correction").click()
    expect(text).to_have_value("まだ書いています")


@pytest.mark.parametrize(
    ("image", "choice", "name"), [(None, "Correct", "Text Correction"), (IMAGE, "Read", "Kanji Renderer")]
)
def test_content_is_dropped_if_the_user_stays_on_the_page(opened: Page, client, image, choice, name):
    opened.route(f"**{IMAGE}", lambda route: route.fulfill(path=FIXTURES / "poster.png", content_type="image/png"))
    opened.get_by_role("link", name="Settings").click()
    opened.get_by_label("API key", exact=True).fill("new-key")
    _share(opened, image, text="空車")
    opened.locator(SHEET).get_by_role("button", name=choice).click()
    answer_question(opened, is_confirmed=False)
    expect(opened.get_by_label("API key", exact=True)).to_have_value("new-key")
    opened.locator(".feature-item", has_text=name).click()
    answer_question(opened)
    expect(opened.locator("[data-start]:visible")).to_be_visible()
    opened.wait_for_timeout(200)
    assert client.get("/api/sessions?kind=kanji").get_json()["sessions"] == []
    if not image:
        expect(opened.locator("#correction-start textarea")).to_have_value("")


def test_text_above_the_limit_of_the_function(opened: Page):
    _share(opened, text="あ" * 10_000)
    opened.locator(SHEET).get_by_role("button", name="Look up").click()
    text = opened.locator("#dictionary-start textarea")
    expect(text).to_have_value("あ" * 10_000)
    opened.locator("#dictionary-start").get_by_role("button", name="Search").click()
    expect(opened.locator("#toast")).to_contain_text("must not be longer than")
    expect(text).to_have_value("あ" * 10_000)


@pytest.mark.parametrize("address", ["#/correction", "#/kanji"])
def test_image_to_read(opened: Page, app_url, client, address):
    opened.goto(f"{app_url}/{address}")
    opened.route(f"**{IMAGE}", lambda route: route.fulfill(path=FIXTURES / "poster.png", content_type="image/png"))
    for count in (1, 2):  # the second one while the first is open
        _share(opened, IMAGE)
        opened.locator(SHEET).get_by_role("button", name="Read").click()
        expect(opened.locator(SHEET)).to_be_hidden()
        expect(opened.locator(".session-item")).to_have_count(count)
        expect(opened.locator(".render")).to_be_visible()
    assert _impressions(client) == []


def test_text_while_a_request_runs(opened: Page, hold):
    release = hold()
    opened.locator(".feature-item", has_text="Text Correction").click()
    opened.fill("#correction-start textarea", LEARNER_TEXT)
    opened.keyboard.press("Enter")
    expect(opened.locator("#correction-area .loading")).to_be_visible()
    _share(opened, text="空車")
    opened.locator(SHEET).get_by_role("button", name="Correct").click()
    expect(opened.locator("#correction-start textarea")).to_have_value("空車")
    release.set()
    opened.locator(".session-item").click()
    expect(opened.locator(".corrected-text")).to_be_visible()
