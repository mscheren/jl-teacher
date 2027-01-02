"""Page of the learning focus (focus-view.js)"""

import pytest
from playwright.sync_api import Page, expect

from jl_teacher.llm.schemas.correction import TranslatedCorrection
from jl_teacher.llm.schemas.focus import LearningFocus, SolvedFocus, SolvedPoint
from tests.fakes import LEARNER_TEXT, UNAVAILABLE, correction, learning_focus

pytestmark = pytest.mark.e2e

REPORT = ".focus-report"
STATUS = "#focus-status"


def _correct(client) -> int:
    session_id = client.post("/api/sessions", json={"kind": "correction"}).get_json()["session"]["id"]
    client.post(f"/api/sessions/{session_id}/correction", json={"text": LEARNER_TEXT})
    return session_id


@pytest.fixture
def corrected(client, llm) -> int:
    """A session with a corrected text, to which the model refers."""
    session_id = _correct(client)
    llm.responses[LearningFocus] = lambda: learning_focus(session_id)
    return session_id


@pytest.fixture
def opened(page: Page, app_url) -> Page:
    page.goto(app_url)
    page.locator("[data-page-link=focus]").click()
    expect(page.locator("#focus-hint")).to_contain_text("from the last 7 days")
    return page


def _create(page: Page) -> None:
    page.get_by_role("button", name="Create now").click()


def test_empty_state(opened: Page):
    assert opened.url.endswith("#/focus")
    expect(opened).to_have_title("Learning Focus - JL Teacher")
    expect(opened.locator("[data-page-link=focus]")).to_have_attribute("aria-current", "page")
    expect(opened.get_by_role("link", name="Settings")).to_have_attribute("aria-current", "false")
    expect(opened.locator("#focus-area")).to_have_text("No learning focus yet.")
    _create(opened)
    expect(opened.locator(STATUS)).to_have_text("There are no sessions from the last 7 days.")


def test_create_and_open_the_source(corrected, opened: Page):
    _create(opened)
    report = opened.locator(REPORT)
    expect(report.get_by_role("heading", level=2)).to_have_text("Particles and past forms")
    expect(report.locator("h3")).to_have_text(["Particle に", "Negative past"])
    expect(report).to_contain_text("Exercise: Say what you did not do yesterday.")
    expect(opened.get_by_role("navigation", name="Earlier learning focus")).to_have_count(0)
    _create(opened)
    expect(opened.locator(STATUS)).to_have_text("There is nothing new since this focus.")
    report.get_by_role("link").click()
    expect(opened.locator("#session-title")).to_contain_text("昨日学校")
    opened.go_back()
    expect(report).to_be_visible()


def test_history(corrected, client, opened: Page, llm):
    _create(opened)
    expect(opened.locator(REPORT)).to_be_visible()
    _correct(client)
    second = learning_focus().model_copy(update={"title": "Second focus"})
    llm.responses[LearningFocus] = lambda: second
    _create(opened)
    title = opened.locator(REPORT).get_by_role("heading", level=2)
    expect(title).to_have_text("Second focus")
    history = opened.get_by_role("navigation", name="Earlier learning focus").get_by_role("link")
    expect(history).to_have_text(["Second focus", "Particles and past forms"])
    history.nth(1).click()
    expect(title).to_have_text("Particles and past forms")
    assert opened.url.endswith("#/focus/1")
    expect(history.nth(1)).to_have_attribute("aria-current", "page")
    opened.reload()
    expect(title).to_have_text("Particles and past forms")
    assert opened.evaluate("window.jlTeacher.back()")
    expect(title).to_have_text("Second focus")
    assert opened.evaluate("window.jlTeacher.back()")
    expect(opened.locator("#start-page")).to_be_visible()


def test_unknown_report_leads_to_the_latest(corrected, client, page: Page, app_url):
    client.post("/api/focus")
    page.goto(f"{app_url}/#/focus/99")
    expect(page.locator("#toast")).to_have_text("Learning focus not found.")
    expect(page.locator(REPORT)).to_be_visible()
    assert page.url.endswith("#/focus")


def test_deleted_source_session(corrected, client, opened: Page):
    _create(opened)
    expect(opened.locator(REPORT)).to_be_visible()
    client.delete(f"/api/sessions/{corrected}")
    opened.reload()
    expect(opened.locator(".focus-sources")).to_have_text(["Deleted session"])


def test_request_continues_while_another_page_is_open(corrected, opened: Page, hold):
    release = hold()
    _create(opened)
    expect(opened.locator("#focus-area")).to_contain_text("Reading your sessions...")
    opened.get_by_role("link", name="Settings").click()
    opened.locator("[data-page-link=focus]").click()
    expect(opened.locator("#focus-area")).to_contain_text("Reading your sessions...")
    expect(opened.get_by_role("button", name="Create now")).to_be_hidden()
    release.set()
    expect(opened.locator(REPORT)).to_be_visible()
    expect(opened.get_by_role("button", name="Create now")).to_be_visible()


def test_cancel(corrected, opened: Page, hold):
    release = hold()
    _create(opened)
    opened.locator("#focus-area").get_by_role("button", name="Cancel").click()
    expect(opened.locator(STATUS)).to_have_text("The request was cancelled.")
    release.set()
    opened.reload()
    expect(opened.locator("#focus-area")).to_have_text("No learning focus yet.")


def test_summary_without_the_model(corrected, opened: Page, llm):
    llm.fail = {"LearningFocus"}
    _create(opened)
    expect(opened.locator(REPORT)).to_contain_text(f"Created without the language model: {UNAVAILABLE}")
    expect(opened.locator(f"{REPORT} h3").first).to_have_text("学校 → 学校に")


def test_answer_is_shown_as_text(corrected, opened: Page, llm):
    answer = learning_focus().model_copy(update={"title": "<img src=x onerror=alert(1)>"})
    llm.responses[LearningFocus] = lambda: answer
    _create(opened)
    expect(opened.locator(REPORT).get_by_role("heading", level=2)).to_have_text("<img src=x onerror=alert(1)>")
    expect(opened.locator(f"{REPORT} img")).to_have_count(0)


def test_close_points_and_show_them_again(corrected, opened: Page):
    _create(opened)
    points, closed = opened.locator(f"{REPORT} ol > li"), opened.locator(".focus-closed")
    expect(points).to_have_count(2)
    expect(closed).to_have_count(0)
    points.first.get_by_role("button", name="I know this").click()
    expect(opened.locator(f"{REPORT} h3")).to_have_text(["Negative past"])
    expect(closed.locator("summary")).to_have_text("1 closed point")
    expect(closed.locator("summary")).to_be_focused()
    points.first.get_by_role("button", name="Wrong").click()
    expect(opened.locator(REPORT)).to_contain_text("You have closed all points.")
    opened.reload()
    closed.locator("summary").click()
    expect(closed.locator("li")).to_contain_text(["I know this", "Wrong"])
    first = closed.get_by_role("button", name="Show again").first
    expect(first).to_have_accessible_description("Particle に")
    first.click()
    expect(opened.locator(f"{REPORT} h3")).to_have_text(["Particle に"])
    expect(points.first.get_by_role("button", name="I know this")).to_be_focused()
    expect(closed.get_by_role("button", name="Show again")).to_be_visible()  # the list stays open


def test_points_of_older_reports_have_no_buttons(corrected, client, conn, opened: Page):
    client.post("/api/focus")
    conn.execute("UPDATE focus_reports SET result = json_remove(result, '$.points[0].uid', '$.points[1].uid')")
    conn.commit()
    opened.reload()
    expect(opened.locator(f"{REPORT} h3")).to_have_count(2)
    expect(opened.locator(f"{REPORT} button")).to_have_count(0)


def test_phone_layout(corrected, client, page: Page, app_url):
    client.post("/api/focus")
    page.set_viewport_size({"width": 360, "height": 700})
    page.goto(app_url)
    page.locator("#drawer-toggle").click()
    page.locator("[data-page-link=focus]").click()
    expect(page.locator(REPORT)).to_be_visible()
    expect(page.locator("body")).not_to_have_class("drawer-open")
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0


def test_hint_at_a_new_focus(corrected, client, page: Page, app_url, llm):
    page.goto(app_url)
    link, badge = page.locator("[data-page-link=focus]"), page.locator("#focus-badge")
    expect(link).to_be_visible()
    expect(badge).to_be_hidden()

    def look():
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")

    client.post("/api/focus")
    look()
    expect(badge).to_be_visible()
    news = page.get_by_role("link", name="Particles and past forms")
    expect(page.locator("#focus-news")).to_have_text("New learning focus: Particles and past forms")
    news.click()
    expect(page.locator(REPORT)).to_be_visible()
    expect(badge).to_be_hidden()
    page.goto(app_url)
    page.reload()
    expect(page.locator("#start-page")).to_be_visible()
    look()
    expect(badge).to_be_hidden()
    link.click()
    _correct(client)
    llm.responses[LearningFocus] = lambda: learning_focus().model_copy(update={"title": "Second focus"})
    client.post("/api/focus")
    look()
    expect(page.locator(REPORT).get_by_role("heading", level=2)).to_have_text("Second focus")
    expect(badge).to_be_hidden()


@pytest.mark.level("N5")
def test_solution_of_an_exercise(client, opened: Page, llm):
    translated = TranslatedCorrection(**correction().model_dump(), translation="I did not go to school yesterday.")
    llm.responses[TranslatedCorrection] = lambda: translated
    _correct(client)
    fields = learning_focus().points[0].model_dump()
    point = SolvedPoint(**(fields | {"exercise": "Fill the gap: 学校_行く。"}), solution="学校に行く。")
    other = point.model_copy(update={"topic": "Other", "solution": "駅に行く。"})
    answer = SolvedFocus(title="に", notification="に", points=[point, other], words=[], impressions=[])
    llm.responses[SolvedFocus] = lambda: answer
    _create(opened)
    expect(opened.get_by_text("学校に行く。")).to_be_hidden()
    opened.locator(REPORT).get_by_text("Solution").first.click()
    expect(opened.get_by_text("学校に行く。")).to_be_visible()
    opened.get_by_role("group", name="Other").get_by_role("button", name="Not useful").click()
    expect(opened.locator(".focus-closed")).to_be_visible()
    expect(opened.get_by_text("学校に行く。")).to_be_visible()
