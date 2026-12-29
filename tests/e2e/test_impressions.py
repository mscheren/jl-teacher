"""Impressions: input and list in the learning focus manager, page of one impression (impression-*.js)."""

import pytest
from playwright.sync_api import Locator, Page, expect

from jl_teacher.llm.schemas.focus import ImpressionPoint, LearningFocus
from jl_teacher.llm.schemas.impression import PhotoReading
from jl_teacher.services.impressions import MAX_TEXT_LENGTH
from tests.conftest import FIXTURES
from tests.e2e.conftest import answer_question
from tests.fakes import SPOKEN_TEXT, UNAVAILABLE, learning_focus, photo_reading

pytestmark = pytest.mark.e2e

TEXT = "ラストオーダーのお時間です"
PHOTO_NAME = "夏祭りのポスター"  # see photo_reading() in tests/fakes.py
WAITING = "Waiting for the next learning focus"


@pytest.fixture
def manager(page: Page, app_url) -> Page:
    page.goto(f"{app_url}/#/focus")
    expect(page.locator("#impression-list")).to_have_text("No impressions are waiting.")
    return page


def _add(client, **fields) -> int:
    return client.post("/api/impressions", data={"text": TEXT, **fields}).get_json()["session"]["id"]


def _add_photo(client) -> int:
    with (FIXTURES / "poster.png").open("rb") as file:
        return client.post("/api/impressions", data={"image": file}).get_json()["session"]["id"]


def _answer(llm, number: int) -> None:
    """The model returns a report with a point about this impression."""
    point = ImpressionPoint(
        topic="お時間です", reason="終わりを伝えます。", example="閉店です。", exercise="", sessions=[number]
    )
    llm.responses[LearningFocus] = lambda: learning_focus().model_copy(update={"points": [], "impressions": [point]})


def _items(page: Page) -> Locator:
    return page.locator(".impression-item")


def _input(page: Page) -> Locator:
    return page.locator("#capture-bar").get_by_label("Text of the impression")


def _write(page: Page, text: str = TEXT) -> None:
    _input(page).fill(text)
    page.locator("#capture-bar").get_by_role("button", name="Add").click()


def test_add_a_text(manager: Page, client):
    _write(manager)
    expect(_items(manager)).to_contain_text([TEXT])
    expect(_items(manager)).to_contain_text([WAITING])
    expect(_input(manager)).to_have_value("")
    [item] = client.get("/api/impressions").get_json()["impressions"]
    assert item["impression"]["source"] == "text"


def test_add_by_voice(manager: Page, client):
    bar = manager.locator("#capture-bar")
    bar.get_by_role("button", name="Speak").click()
    expect(bar.locator(".voice-status")).to_have_text("Click to stop")
    bar.get_by_role("button", name="Stop recording").click()
    expect(_input(manager)).to_have_value(SPOKEN_TEXT)
    bar.get_by_role("button", name="Add").click()
    expect(_items(manager)).to_have_count(1)
    [item] = client.get("/api/impressions").get_json()["impressions"]
    assert item["impression"]["source"] == "voice"


def test_add_a_photo(manager: Page):
    with manager.expect_file_chooser() as chooser:
        manager.locator("#capture-bar").get_by_role("button", name="Choose image").click()
    chooser.value.set_files(FIXTURES / "poster.png")
    expect(_items(manager)).to_contain_text([PHOTO_NAME])
    expect(_items(manager)).to_contain_text([WAITING])


@pytest.mark.parametrize("kind", ["drop", "paste"])
def test_drop_and_paste(manager: Page, dispatch_files, kind):
    dispatch_files("#impressions", kind)
    expect(_items(manager)).to_contain_text([PHOTO_NAME])


def test_text_that_is_not_stored_stays(manager: Page):
    _write(manager, "あ" * (MAX_TEXT_LENGTH + 1))
    expect(manager.locator("#toast")).to_contain_text(f"must not be longer than {MAX_TEXT_LENGTH} characters")
    expect(_input(manager)).to_have_value("あ" * (MAX_TEXT_LENGTH + 1))
    expect(_items(manager)).to_have_count(0)


def test_started_text_stays_when_the_page_is_left(manager: Page):
    _input(manager).fill(TEXT)
    manager.get_by_role("link", name="Settings").click()
    manager.get_by_role("link", name="Learning Focus").click()
    expect(_input(manager)).to_have_value(TEXT)


def test_photo_is_read_again(client, page: Page, app_url, llm):
    _add_photo(client)
    llm.fail = {"PhotoReading"}
    page.goto(f"{app_url}/#/focus")
    expect(_items(page)).to_contain_text([f"Not read yet: {UNAVAILABLE}"])
    llm.fail = set()
    page.get_by_role("button", name="Try again").click()
    expect(_items(page)).to_contain_text([PHOTO_NAME])


def test_used_impression_leads_to_its_report(client, page: Page, app_url, llm):
    _answer(llm, _add(client))
    client.post("/api/focus")
    page.goto(f"{app_url}/#/focus")
    expect(page.locator("#impression-list > p")).to_have_text("No impressions are waiting.")
    page.get_by_text("Already offered (1)").click()
    page.get_by_role("link", name="Used in a learning focus").click()
    expect(page.locator(".focus-report h3")).to_have_text("お時間です")
    expect(page.locator("#impressions")).to_be_hidden()
    expect(page.get_by_role("button", name="Create now")).to_be_hidden()
    page.locator(".focus-sources").get_by_role("link", name=TEXT).click()
    expect(page.locator("#impression-title")).to_have_text(TEXT)
    page.get_by_role("button", name="Practise again").click()
    expect(page.locator("#impression-state")).to_have_text(WAITING)


def test_created_report_changes_the_status(manager: Page, client, llm):
    _write(manager)
    expect(_items(manager)).to_have_count(1)
    [item] = client.get("/api/impressions").get_json()["impressions"]
    _answer(llm, item["session"]["id"])
    manager.get_by_role("button", name="Create now").click()
    expect(manager.locator(".focus-report h3")).to_have_text("お時間です")
    expect(manager.locator("#impression-list summary")).to_have_text("Already offered (1)")


def test_edit(client, page: Page, app_url):
    number = _add(client)
    page.goto(f"{app_url}/#/focus")
    page.get_by_role("link", name=TEXT).click()
    expect(page).to_have_title("Impression - JL Teacher")
    page.get_by_label("Text", exact=True).fill("お先に失礼します")
    page.get_by_label("Note").fill("office")
    page.get_by_role("button", name="Save").click()
    expect(page.locator("#impression-saved")).to_have_text("Saved.")
    expect(page.locator("#impression-title")).to_have_text("お先に失礼します")
    stored = client.get(f"/api/sessions/{number}").get_json()["impression"]
    assert (stored["text"], stored["note"]) == ("お先に失礼します", "office")
    page.get_by_label("Text", exact=True).fill("")
    page.get_by_role("button", name="Save").click()
    expect(page.locator("#toast")).to_have_text("The text is empty.")


def test_note_is_kept_while_the_photo_is_read(client, page: Page, app_url, hold):
    number = _add_photo(client)
    release = hold()
    page.goto(f"{app_url}/#/focus")
    expect(_items(page)).to_contain_text(["Reading the photo..."])
    page.evaluate(f"location.hash = '#/impression/{number}'")
    expect(page.locator("#impression-state")).to_have_text("Reading the photo...")
    expect(page.get_by_label("Text", exact=True)).to_be_hidden()
    page.get_by_label("Note").fill("station")
    release.set()
    expect(page.locator("#impression-title")).to_have_text(PHOTO_NAME)
    expect(page.get_by_label("Text", exact=True)).to_have_value("なつまつり\n8月3日")
    expect(page.get_by_label("Note")).to_have_value("station")


def test_delete(client, page: Page, app_url):
    number = _add(client)
    _add(client, text="空車")
    page.goto(f"{app_url}/#/impression/{number}")
    page.get_by_role("button", name="Delete").click()
    answer_question(page)
    expect(_items(page)).to_have_count(1)
    assert page.url.endswith("#/focus")
    page.get_by_role("button", name="Delete: 空車").click()
    answer_question(page)
    expect(page.locator("#impression-list")).to_have_text("No impressions are waiting.")


@pytest.mark.parametrize("kind", ["missing", "correction"])
def test_unknown_impression_leads_to_the_manager(client, page: Page, app_url, kind):
    number = 99 if kind == "missing" else client.post("/api/sessions", json={"kind": kind}).get_json()["session"]["id"]
    page.goto(f"{app_url}/#/impression/{number}")
    expect(page.locator("#toast")).to_contain_text("not found")
    expect(page.locator("#focus-page")).to_be_visible()


def test_back_button(client, page: Page, app_url):
    page.goto(f"{app_url}/#/impression/{_add(client)}")
    expect(page.locator("#impression-title")).to_have_text(TEXT)
    assert page.evaluate("window.jlTeacher.back()")
    expect(page.locator("#impressions")).to_be_visible()
    assert page.evaluate("window.jlTeacher.back()")
    expect(page.locator("#start-page")).to_be_visible()


def test_content_is_shown_as_text(client, page: Page, app_url):
    _add(client, text="<img src=x onerror=alert(1)>")
    page.goto(f"{app_url}/#/focus")
    expect(_items(page).get_by_role("link")).to_have_text("<img src=x onerror=alert(1)>")
    expect(_items(page).locator("img")).to_have_count(0)


@pytest.mark.parametrize("width", [360, 1300])
def test_layout(client, page: Page, app_url, llm, width):
    _answer(llm, _add(client))
    client.post("/api/focus")
    _add_photo(client)
    _add(client, text="とても長い看板の文章" * 12)
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{app_url}/#/focus")
    expect(_items(page)).to_have_count(3)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    impressions, report = page.locator("#impressions").bounding_box(), page.locator(".focus-report").bounding_box()
    assert impressions and report
    if width == 360:
        assert impressions["y"] < report["y"]
    else:
        assert impressions["x"] >= report["x"] + report["width"]


def _hold_route(page: Page, pattern: str) -> list:
    """Hold back the next request to an address until `routes[0].continue_()`."""
    routes: list = []
    page.route(pattern, routes.append, times=1)
    return routes


def test_late_answer_does_not_replace_another_impression(client, page: Page, app_url, llm):
    first, second = _add(client), _add(client, text="空車")
    _answer(llm, first)
    client.post("/api/focus")
    page.goto(f"{app_url}/#/impression/{first}")
    routes = _hold_route(page, "**/impression/again")
    with page.expect_request("**/impression/again"):
        page.get_by_role("button", name="Practise again").click()
    page.evaluate(f"location.hash = '#/impression/{second}'")
    expect(page.locator("#impression-title")).to_have_text("空車")
    with page.expect_response("**/impression/again"):
        routes[0].continue_()
    page.wait_for_timeout(200)
    expect(page.locator("#impression-title")).to_have_text("空車")
    expect(page.get_by_label("Text", exact=True)).to_have_value("空車")


def test_manager_returns_after_a_report_was_opened_during_the_creation(client, page: Page, app_url, llm, hold):
    _answer(llm, _add(client))
    client.post("/api/focus")
    _add(client, text="空車")
    page.goto(f"{app_url}/#/focus")
    expect(_items(page)).to_have_count(2)
    release = hold()
    page.get_by_role("button", name="Create now").click()
    page.evaluate("location.hash = '#/focus/1'")
    expect(page.locator("#impressions")).to_be_hidden()
    release.set()
    expect(page.locator("#impressions")).to_be_visible()
    expect(page.get_by_role("button", name="Create now")).to_be_visible()


def test_input_while_another_one_is_stored(manager: Page, dispatch_files):
    routes = _hold_route(manager, "**/api/impressions")
    with manager.expect_request("**/api/impressions"):
        _write(manager)
    _input(manager).fill("空車")
    dispatch_files("#impressions", "drop")
    routes[0].continue_()
    expect(_items(manager)).to_contain_text([PHOTO_NAME, TEXT])
    expect(_input(manager)).to_have_value("空車")


def _readings(llm) -> int:
    return sum(name == "parse:PhotoReading" for name, _ in llm.calls)


def test_failed_photo_is_not_read_again_by_itself(client, page: Page, app_url, llm):
    for _ in range(2):
        _add_photo(client)
    llm.fail = {"PhotoReading"}
    page.goto(f"{app_url}/#/focus")
    expect(_items(page)).to_contain_text([f"Not read yet: {UNAVAILABLE}", "Not read yet"])
    expect(page.locator("#photo-status")).to_have_text(f"A photo was not read: {UNAVAILABLE}")
    _write(page)
    expect(_items(page)).to_have_count(3)
    assert _readings(llm) == 1


def test_unusable_photo_does_not_stop_the_others(client, page: Page, app_url, llm):
    for _ in range(2):
        _add_photo(client)
    answers = [photo_reading(lines=[], content=""), photo_reading()]
    llm.responses[PhotoReading] = lambda: answers.pop(0)
    page.goto(f"{app_url}/#/focus")
    expect(_items(page)).to_contain_text(["could not describe the photo", PHOTO_NAME])


def test_focus_stays_on_the_impression(client, page: Page, app_url, llm):
    _add_photo(client)
    llm.fail = {"PhotoReading"}
    page.goto(f"{app_url}/#/focus")
    button = page.get_by_role("button", name="Try again")
    button.focus()
    llm.fail = set()
    page.keyboard.press("Enter")
    expect(_items(page).get_by_role("link", name=PHOTO_NAME)).to_be_focused()
    expect(page.locator("#photo-status")).to_have_text("All photos were read.")
    page.get_by_role("button", name="Delete").click()
    answer_question(page)
    expect(page.locator("#impressions-title")).to_be_focused()


def test_touch_targets(client, browser, app_url, llm):
    _answer(llm, _add(client, text="空"))
    client.post("/api/focus")
    _add(client, text="車")
    with browser.new_context(viewport={"width": 360, "height": 740}, has_touch=True, is_mobile=True) as context:
        page = context.new_page()
        page.goto(f"{app_url}/#/focus")
        page.locator("#impressions summary").tap()
        for control in page.locator("#impressions").locator("button:visible, a:visible, summary").all():
            box = control.bounding_box()
            assert box and box["height"] >= 44 and box["width"] >= 44, control.inner_text()


@pytest.fixture
def start(page: Page, app_url) -> Page:
    page.goto(app_url)
    expect(page.locator("#start-impressions")).to_be_visible()
    return page


def test_add_a_text_on_the_start_page(start: Page):
    bar = start.locator("#start-capture")
    bar.get_by_label("Text of the impression").fill(TEXT)
    bar.get_by_role("button", name="Add").click()
    bar.get_by_role("link", name="Add a note").click()
    expect(start.locator("#impression-title")).to_have_text(TEXT)
    start.locator(".sidebar .brand").click()
    start.locator("#start-impressions").get_by_role("link", name="learning focus").click()
    expect(_items(start)).to_contain_text([TEXT])


@pytest.mark.parametrize("kind", ["drop", "paste"])
def test_add_a_photo_on_the_start_page(start: Page, dispatch_files, client, kind):
    dispatch_files("#start-impressions", kind)
    expect(start.locator("#start-capture")).to_contain_text("Added.")
    start.get_by_role("link", name="Learning Focus", exact=True).click()
    expect(_items(start)).to_have_count(1)
    expect(_items(start)).to_contain_text([PHOTO_NAME])


def test_recording_ends_when_the_start_page_is_left(start: Page):
    bar = start.locator("#start-capture")
    bar.get_by_role("button", name="Speak").click()
    expect(bar.locator(".voice-status")).to_have_text("Click to stop")
    start.locator(".feature-item", has_text="Dictionary").click()
    expect(bar.locator(".voice-bar")).to_have_attribute("data-voice", "idle")


@pytest.mark.parametrize(("width", "columns"), [(360, 1), (1300, 2)])
def test_start_page_layout(page: Page, app_url, width, columns):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(app_url)
    boxes = [card.bounding_box() for card in page.locator(".feature-card").all()]
    assert len({box["x"] for box in boxes if box}) == columns
    assert page.evaluate("document.querySelector('.main').scrollWidth <= document.querySelector('.main').clientWidth")


def test_photo_button_is_visible_on_a_phone(browser, app_url):
    with browser.new_context(viewport={"width": 412, "height": 839}, has_touch=True, is_mobile=True) as context:
        page = context.new_page()
        page.goto(app_url)
        expect(page.locator("#start-capture").get_by_role("button", name="Take photo")).to_be_in_viewport(ratio=1)


def test_late_answer_of_the_start_page_appears_in_the_manager(start: Page):
    routes = _hold_route(start, "**/api/impressions")
    bar = start.locator("#start-capture")
    bar.get_by_label("Text of the impression").fill(TEXT)
    with start.expect_request("**/api/impressions"):
        bar.get_by_role("button", name="Add").click()
    start.locator("[data-page-link=focus]").click()
    expect(start.locator("#impression-list")).to_have_text("No impressions are waiting.")
    routes[0].continue_()
    expect(_items(start)).to_have_count(1)
    start.locator("[data-page-link=settings]").click()
    start.locator(".sidebar .brand").click()
    expect(bar.get_by_role("link", name="Add a note")).to_have_count(0)
