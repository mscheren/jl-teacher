"""Texts of the interface in JavaScript (texts.js)"""

import json
import re

import pytest
from playwright.sync_api import Error, Page

pytestmark = pytest.mark.e2e

TEXTS = {
    "a.name": "Delete {name} ({other})?",
    "a.count": {"one": "{count} day", "other": "{count} days"},
    "a.link": "Open |{name}| now",
}


@pytest.fixture
def call(page: Page, app_url):
    """Calls a function of texts.js on a page with TEXTS."""

    def answer(route):
        response = route.fetch()
        start, _, rest = response.text().partition('id="texts">')
        entries = {**json.loads(rest.partition("</script>")[0]), **TEXTS}
        route.fulfill(
            response=response, body=f'{start}id="texts">{json.dumps(entries)}</script>' + rest.partition("</script>")[2]
        )

    page.route(re.compile(r"/$"), answer)
    page.goto(app_url)
    return lambda name, key, values: page.evaluate(
        "async ([name, key, values]) => (await import('/static/js/texts.js'))[name](key, values)", [name, key, values]
    )


def test_values_are_not_interpreted(call):
    assert call("t", "a.name", {"name": "$& {other}", "other": "$1"}) == "Delete $& {other} ($1)?"


@pytest.mark.parametrize(("count", "text"), [(0, "0 days"), (1, "1 day"), (2, "2 days")])
def test_plural_forms(call, count, text):
    assert call("t", "a.count", {"count": count}) == text


def test_marked_part(call):
    assert call("parts", "a.link", {"name": "x|y"}) == ["Open ", "x|y", " now"]


def test_missing_value(call):
    with pytest.raises(Error, match="Value missing for {other}"):
        call("t", "a.name", {"name": "x"})
