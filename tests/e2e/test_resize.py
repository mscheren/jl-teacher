"""Resizable sidebar (resize.js): drag, keyboard, double click, stored width, limits."""

import pytest
from playwright.sync_api import Page

pytestmark = pytest.mark.e2e

DEFAULT, MINIMUM, MAXIMUM = 270, 200, 520


def width(page: Page) -> float:
    return page.evaluate("document.querySelector('.sidebar').getBoundingClientRect().width")


def drag_by(page: Page, dx: float) -> None:
    box = page.locator("#sidebar-resizer").bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + 200
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=8)
    page.mouse.up()


def test_drag_resizes_and_the_width_is_kept(page: Page, app_url):
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(app_url)
    assert width(page) == DEFAULT
    drag_by(page, 100)
    assert abs(width(page) - (DEFAULT + 100)) <= 3
    kept = width(page)
    page.reload()
    assert width(page) == kept


def test_drag_stops_at_the_limits(page: Page, app_url):
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(app_url)
    drag_by(page, -500)
    assert width(page) == MINIMUM
    drag_by(page, 900)
    assert width(page) == MAXIMUM


def test_maximum_is_half_of_a_small_window(page: Page, app_url):
    page.set_viewport_size({"width": 800, "height": 800})
    page.goto(app_url)
    drag_by(page, 600)
    assert width(page) == 400


def test_keyboard_and_double_click(page: Page, app_url):
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(app_url)
    separator = page.locator("#sidebar-resizer")
    separator.focus()
    page.keyboard.press("ArrowRight")
    assert width(page) == DEFAULT + 20
    assert separator.get_attribute("aria-valuenow") == str(DEFAULT + 20)
    page.keyboard.press("Home")
    assert width(page) == MINIMUM
    page.keyboard.press("End")
    assert width(page) == MAXIMUM
    separator.dblclick()
    assert width(page) == DEFAULT
    assert page.evaluate("localStorage.getItem('jl-teacher-sidebar-width')") is None
