"""Google Drive on the settings page with a simulated login page."""

import json

import pytest
from playwright.sync_api import expect

from jl_teacher import create_app
from tests.e2e.conftest import answer_question
from tests.fake_drive import CLIENT_ID, CLIENT_SECRET, EMAIL

pytestmark = pytest.mark.e2e


@pytest.fixture
def google(page, drive):
    """The user agrees on the login page at once."""

    def agree(route):
        address = json.dumps(drive.agree(route.request.url))
        route.fulfill(content_type="text/html", body=f"<script>location.replace({address})</script>")

    page.route("https://accounts.google.com/**", agree)
    return drive


@pytest.fixture
def form(page, app_url):
    page.goto(f"{app_url}/#/settings")
    page.get_by_label("Storage", exact=True).select_option("google_drive")
    return page.locator("#storage-area")


def _file(content):
    return {"name": "client_secret.json", "mimeType": "application/json", "buffer": content.encode()}


def _press(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def _sign_in(page, form):
    content = json.dumps({"installed": {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}})
    form.get_by_label("JSON file").set_input_files(_file(content))
    expect(form.get_by_label("Client id")).to_have_value(CLIENT_ID)
    _press(page, "Sign in with Google")
    expect(form).to_contain_text(f"Signed in at Google Drive as {EMAIL}")


def test_login_and_connection(page, form, google):
    _sign_in(page, form)
    expect(page.locator("#storage-section")).to_be_in_viewport()
    assert google.files == {}
    _press(page, "Connect")
    answer_question(page)
    expect(form).to_contain_text(f"Google Drive: {EMAIL}")
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    google.revoke()
    _press(page, "Synchronize now")
    expect(form.locator(".form-error")).to_contain_text("sign in again")
    _press(page, "Sign in again")
    expect(page.locator("#sync-state")).to_have_text("Synchronized")
    expect(page.get_by_role("button", name="Sign in again")).to_have_count(0)


def test_cancel_after_the_login(page, form, google):
    _sign_in(page, form)
    _press(page, "Cancel")
    expect(page.get_by_label("Storage", exact=True)).to_be_visible()
    assert not any("upload" in request for request in google.requests)


def test_failed_login(page, form, google):
    form.get_by_label("Client id").fill(CLIENT_ID)
    form.get_by_label("Client secret").fill("wrong")
    _press(page, "Sign in with Google")
    expect(form).to_contain_text("Google does not accept the client.")
    expect(page.get_by_label("Storage", exact=True)).to_be_visible()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (json.dumps({"web": {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}}), "another type"),
        ("{}", "not the JSON file"),
        ("null", "not the JSON file"),
        ("x", "not the JSON file"),
    ],
)
def test_wrong_file(form, content, message):
    form.get_by_label("JSON file").set_input_files(_file(content))
    expect(form).to_contain_text(message)
    expect(form.get_by_label("Client id")).to_have_value("")


def test_incomplete_client(page, form):
    _press(page, "Sign in with Google")
    expect(page.locator("#storage-status")).to_have_text("Please complete the fields of the storage.")


class TestOtherBrowser:
    """On Android the login takes place in the browser of the phone."""

    @pytest.fixture
    def pages(self):
        return []

    @pytest.fixture
    def app(self, settings, llm, dictionary, pages):
        return create_app(settings, llm, dictionary, open_browser=pages.append)

    @pytest.fixture
    def waiting(self, form, page, pages):
        form.get_by_label("Client id").fill(CLIENT_ID)
        form.get_by_label("Client secret").fill(CLIENT_SECRET)
        _press(page, "Sign in with Google")
        expect(form).to_contain_text("Continue in the browser.")
        return form

    def test_login(self, waiting, page, drive, pages):
        page.evaluate("Object.defineProperty(document, 'hidden', { value: true, configurable: true })")
        assert "Return to the app" in page.request.get(drive.agree(pages[0])).text()
        page.wait_for_timeout(1500)  # longer than the interval in which the state is requested
        assert drive.requests == []
        page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
        expect(waiting).to_contain_text(f"Signed in at Google Drive as {EMAIL}")

    def test_copied_address(self, waiting, page, drive, pages):
        waiting.get_by_text("The browser shows an error").click()
        waiting.get_by_label("Address").fill("x")
        _press(page, "Use the address")
        expect(page.locator("#storage-status")).to_contain_text("not valid")
        page.wait_for_timeout(1500)  # the state is requested again and must not remove the input
        expect(waiting.get_by_label("Address")).to_have_value("x")
        waiting.get_by_label("Address").fill(drive.agree(pages[0]))
        _press(page, "Use the address")
        expect(waiting).to_contain_text(f"Signed in at Google Drive as {EMAIL}")

    def test_cancel(self, waiting, page):
        _press(page, "Cancel")
        expect(page.get_by_label("Storage", exact=True)).to_be_visible()
        expect(waiting).not_to_contain_text("Continue in the browser.")
