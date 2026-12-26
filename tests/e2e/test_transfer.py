"""Export and import on the start page (transfer.js)."""

import pytest
from playwright.sync_api import Page, Route, expect

from jl_teacher.repository import sessions
from jl_teacher.repository.sessions import Kind

pytestmark = pytest.mark.e2e


@pytest.fixture
def export(page: Page, app_url, conn, tmp_path):
    """An export with two sessions, of which one was deleted afterwards. The start page is open."""
    first = sessions.create_session(conn, Kind.KANJI)
    sessions.create_session(conn, Kind.CORRECTION)
    conn.commit()
    page.goto(app_url)
    with page.expect_download() as download:
        page.get_by_role("link", name="Export sessions").click()
    assert download.value.suggested_filename.startswith("jl-teacher-")
    path = tmp_path / "export.db"
    download.value.save_as(path)
    sessions.delete_session(conn, first)
    conn.commit()
    return path


def _import(page: Page, path) -> None:
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Import sessions").click()
    chooser.value.set_files(path)


def test_export_and_import(page: Page, export):
    status = page.locator("#import-status")
    _import(page, export)
    expect(status).to_have_text("1 session added, 1 skipped (already in the app).")
    _import(page, export)
    expect(status).to_have_text("0 sessions added, 2 skipped (already in the app).")
    page.locator(".feature-card", has_text="Kanji Renderer").click()
    expect(page.locator(".session-item")).to_have_count(1)


def test_invalid_file(page: Page, app_url, tmp_path):
    page.set_viewport_size({"width": 412, "height": 700})  # the message is below the visible area
    path = tmp_path / "notes.txt"
    path.write_text("no database", encoding="utf-8")
    page.goto(app_url)
    _import(page, path)
    expect(page.locator("#import-status")).to_contain_text("not an export of JL Teacher")
    expect(page.locator("#import-status")).to_be_in_viewport(ratio=1)
    expect(page.get_by_role("button", name="Import sessions")).to_be_enabled()


def test_open_list_is_loaded_after_the_import(page: Page, export):
    held: list[Route] = []
    page.route("**/api/import", held.append)
    with page.expect_request("**/api/import"):
        _import(page, export)
    page.locator(".feature-item", has_text="Kanji Renderer").click()
    expect(page.locator("#session-list")).to_have_text("No analyses yet.")
    held[0].continue_()
    expect(page.locator(".session-item")).to_have_count(1)
