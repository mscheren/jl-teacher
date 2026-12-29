"""Cloud storage in the browser: connect dialog, state, changes from another device (`other`)."""

import re
from contextlib import closing
from dataclasses import replace

import pytest
from playwright.sync_api import expect

from jl_teacher import create_app
from jl_teacher.db import connect
from jl_teacher.repository import messages, sessions
from jl_teacher.services.impressions import add_text
from jl_teacher.web.storage import synchronizer
from tests.e2e.conftest import answer_question
from tests.fake_webdav import PASSWORD, URL, USER
from tests.fakes import JAPANESE_ANSWER, LEARNER_TEXT, FakeDictionary, FakeLLMClient

pytestmark = pytest.mark.e2e


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "shared"
    path.mkdir()
    return path


class _Other:
    """Another device. Its database is changed directly."""

    def __init__(self, settings, folder):
        self.path = settings.db_path
        self.app = create_app(settings, FakeLLMClient(), FakeDictionary())
        body = {"type": "folder", "path": str(folder)}
        assert self.app.test_client().put("/api/storage", json=body).status_code == 200

    def change(self, action):
        """Get the latest sessions, change something and synchronize it."""
        assert synchronizer(self.app).run_and_wait(10)
        with closing(connect(self.path)) as conn:
            action(conn)
            conn.commit()
        assert synchronizer(self.app).run_and_wait(10)


@pytest.fixture
def other(settings, tmp_path, folder):
    return _Other(replace(settings, db_path=tmp_path / "other" / "app.db"), folder)


@pytest.fixture
def connected(page, app_url, folder):
    """Connect the folder on the settings page and return the question that was confirmed."""

    def run():
        _enter_folder(page, app_url, folder)
        return answer_question(page)

    return run


def _press(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def _enter_folder(page, app_url, path):
    page.goto(f"{app_url}/#/settings")
    page.get_by_label("Folder", exact=True).fill(str(path))
    _press(page, "Connect")


def _correct(page, app_url):
    """Create a session with a corrected text and leave it open."""
    page.goto(f"{app_url}/#/correction")
    page.fill("#correction-start textarea", LEARNER_TEXT)
    page.click("#correction-start [type=submit]")
    expect(page.locator("#correction-area")).to_contain_text("飼っています")


def _synchronize(page):
    page.request.post(page.url.split("#")[0] + "api/storage/sync", data={"deletions": "ask"})


def test_connect_and_disconnect(page, connected, folder, other):
    state = page.locator("#sync-state")
    other.change(lambda conn: sessions.create_session(conn, sessions.Kind.KANJI))
    question = connected()
    expect(page.locator("#storage-area")).to_contain_text("Last synchronization")
    assert "This device has 0 sessions, the storage 1 session." in question
    assert "not encrypted" in question
    expect(state).to_have_text("Synchronized")
    page.click(".feature-menu >> text=Kanji Renderer")
    expect(page.locator(".session-item")).to_have_count(1)
    state.click()
    _press(page, "Disconnect")
    answer_question(page)
    expect(page.get_by_role("button", name="Connect", exact=True)).to_be_visible()
    expect(state).to_be_hidden()
    assert len(list(folder.iterdir())) == 1


def test_declined_question_connects_nothing(page, app_url, folder):
    _enter_folder(page, app_url, folder)
    answer_question(page, is_confirmed=False)
    expect(page.locator("#storage-status")).to_have_text("")
    expect(page.get_by_label("Folder", exact=True)).to_have_value(str(folder))
    assert page.request.get(f"{app_url}/api/storage").json()["connection"] is None


def test_late_question_is_not_shown_on_another_page(page, app_url, folder):
    held = []
    page.route("**/api/storage/preview", held.append)
    _enter_folder(page, app_url, folder)
    expect(page.locator("#storage-status")).to_have_text("Checking the storage...")
    page.get_by_role("link", name="Learning Focus").click()
    expect(page.locator("#storage-area")).to_be_hidden()
    with page.expect_response("**/api/storage/preview"):
        held[0].continue_()
    page.wait_for_timeout(200)
    expect(page.locator("#confirm")).to_be_hidden()


def test_errors(page, app_url, connected, folder):
    _enter_folder(page, app_url, folder / "missing")
    expect(page.locator("#storage-status")).to_contain_text("does not exist")
    expect(page.locator("#confirm")).to_be_hidden()
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    folder.rename(folder.with_name("moved"))
    _press(page, "Synchronize now")
    expect(page.locator("#sync-state")).to_have_text("Synchronization failed")
    expect(page.locator("#storage-area .form-error")).to_contain_text("does not exist")


def test_damaged_session_is_reported(page, app_url, connected, settings):
    for _ in range(2):
        _correct(page, app_url)
    with closing(connect(settings.db_path)) as conn:
        conn.execute("UPDATE corrections SET result = '{' WHERE session_id = 1")
        conn.commit()
    connected()
    expect(page.locator("#sync-state")).to_have_text("1 session was skipped")
    expect(page.locator("#sync-state")).to_have_class(re.compile("problem"))
    expect(page.locator("#storage-area .form-error")).to_contain_text("1 session is damaged and was skipped")


def test_reset_disconnects(page, connected):
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    _press(page, "Reset")
    answer_question(page)
    expect(page.locator("#sync-state")).to_be_hidden()
    expect(page.get_by_role("button", name="Connect", exact=True)).to_be_visible()


def test_delete_cloud_data(page, app_url, connected, folder):
    _correct(page, app_url)
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    _press(page, "Delete cloud data")
    answer_question(page)
    expect(page.get_by_role("button", name="Connect", exact=True)).to_be_visible()
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize(("button", "count"), [("Delete", 1), ("Restore", 8)])
def test_question_about_many_deletions(page, app_url, connected, button, count):
    for _ in range(8):
        page.request.post(f"{app_url}/api/sessions", data={"kind": "kanji"})
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    for session_id in range(1, 8):
        page.request.delete(f"{app_url}/api/sessions/{session_id}")
    _press(page, "Synchronize now")
    expect(page.locator(".storage-question")).to_contain_text("7 sessions were deleted")
    expect(page.locator("#sync-state")).to_have_text("Synchronization needs your answer")
    _press(page, button)
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    page.click(".feature-menu >> text=Kanji Renderer")
    expect(page.locator(".session-item")).to_have_count(count)


def _add_answer(conn):
    messages.add_message(conn, 1, "user", "From the other device")
    messages.add_message(conn, 1, "assistant", JAPANESE_ANSWER)
    sessions.rename_session(conn, 1, "New name")


def test_open_session_is_updated(page, app_url, connected, other):
    _correct(page, app_url)
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    page.goto(f"{app_url}/#/correction/1")
    page.fill("#chat-input", "Unsent question")
    other.change(_add_answer)
    _synchronize(page)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")  # instead of waiting for the next check
    expect(page.locator(".session-item .name")).to_have_text("New name")
    page.wait_for_timeout(300)
    expect(page.locator("#chat-messages")).not_to_contain_text("From the other device")
    expect(page.locator("#chat-input")).to_have_value("Unsent question")
    page.fill("#chat-input", "")
    expect(page.locator("#chat-messages")).to_contain_text("From the other device", timeout=8000)
    expect(page.locator("#session-title")).to_have_text("New name")


def test_open_window_is_not_disturbed(page, app_url, connected, other):
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    page.fill("#conversation-text", "すみません。")
    page.keyboard.press("Enter")
    expect(page.locator(".message.assistant")).to_be_visible()
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    page.goto(f"{app_url}/#/conversation/1")
    page.get_by_role("button", name="Answer Assistant").click()
    page.fill("#sheet textarea", "One ramen")
    other.change(_add_answer)
    _synchronize(page)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator(".session-item .name")).to_have_text("New name")
    page.wait_for_timeout(300)
    expect(page.locator("#sheet textarea")).to_have_value("One ramen")
    expect(page.locator("#conversation-messages")).not_to_contain_text("From the other device")
    page.keyboard.press("Escape")
    expect(page.locator("#session-view")).to_contain_text("From the other device", timeout=8000)


def test_open_session_that_was_deleted(page, app_url, connected, other):
    _correct(page, app_url)
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    page.goto(f"{app_url}/#/correction/1")
    expect(page.locator("#session-title")).to_be_visible()
    other.change(lambda conn: sessions.delete_session(conn, 1))
    _synchronize(page)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator("#toast")).to_have_text("This session was deleted on another device.")
    expect(page.locator("#correction-start textarea")).to_be_visible()
    expect(page.locator(".session-item")).to_have_count(0)


def test_impressions_follow_the_synchronization(page, app_url, connected, other):
    first, second = "空車", "お先に失礼します"
    added = page.request.post(f"{app_url}/api/impressions", form={"text": first})
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    page.goto(f"{app_url}/#/focus")
    expect(page.locator(".impression-item")).to_have_count(1)
    other.change(lambda conn: add_text(conn, second, "text", ""))
    _synchronize(page)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator(".impression-item")).to_have_count(2)
    page.get_by_role("link", name=first).click()
    page.get_by_label("Note").fill("taxi")
    other.change(lambda conn: sessions.delete_session(conn, added.json()["session"]["id"]))
    _synchronize(page)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator("#toast")).to_have_text("Session not found.")
    expect(page.locator(".impression-item")).to_have_count(1)


def test_late_answer_does_not_replace_a_newer_state(page, connected):
    connected()
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    late = []
    page.route("**/api/storage?since=*", lambda route: late.append((route, route.fetch())))
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(300)
    assert late
    _press(page, "Disconnect")
    answer_question(page)
    expect(page.locator("#sync-state")).to_be_hidden()
    for route, response in late:
        route.fulfill(response=response)
    page.wait_for_timeout(300)
    expect(page.locator("#sync-state")).to_be_hidden()


@pytest.mark.parametrize(
    ("storage", "label", "address"),
    [
        ("nextcloud", "Address of the server", "https://cloud.example.com/"),
        ("webdav", "Address of the folder", URL),
    ],
)
def test_webdav(page, app_url, webdav_server, storage, label, address):
    page.goto(f"{app_url}/#/settings")
    page.get_by_label("Storage", exact=True).select_option(storage)
    page.get_by_label(label).fill(address)
    page.get_by_label("User name").fill(USER)
    page.locator("[name='storage.password']").fill("wrong")
    _press(page, "Connect")
    expect(page.locator("#storage-status")).to_contain_text("server rejects the login")
    page.locator("[name='storage.password']").fill(PASSWORD)
    _press(page, "Connect")
    answer_question(page)
    expect(page.locator("#storage-area")).to_contain_text(f"WebDAV: {USER}, {URL}")
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
