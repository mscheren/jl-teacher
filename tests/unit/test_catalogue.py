import json
import re

import pytest

from jl_teacher.catalogue import Catalogue, Entry, Japanese, Text, UserError, catalogue, read_entries

ENGLISH: dict[str, Entry] = {"greeting": "Hello {name}", "days": {"one": "{count} day", "other": "{count} days"}}


@pytest.mark.parametrize(("count", "text"), [(0, "0 days"), (1, "1 day"), (2, "2 days")])
def test_plural_forms(count, text):
    assert Catalogue("en", ENGLISH, ENGLISH).text("days", count=count) == text


def test_zero_is_singular_in_french():
    french = Catalogue("fr", {"days": {"one": "{count} jour", "other": "{count} jours"}}, ENGLISH)
    assert [french.text("days", count=count) for count in (0, 1, 2)] == ["0 jour", "1 jour", "2 jours"]


def test_values_are_not_interpreted():
    assert Catalogue("en", ENGLISH, ENGLISH).text("greeting", name="{name} {0}") == "Hello {name} {0}"


def test_default_language_replaces_missing_texts(caplog):
    german = Catalogue("de", {"days": {"one": "{count} Tag", "other": "{count} Tage"}}, ENGLISH)
    assert german.text("days", count=2) == "2 Tage"
    assert not caplog.records
    assert german.text("greeting", name="A") == "Hello A"
    assert "greeting" in caplog.text


@pytest.mark.parametrize("key", ["unknown", "greeting"])
def test_missing_text_or_value_is_an_error(key):
    with pytest.raises(KeyError):
        Catalogue("en", ENGLISH, ENGLISH).text(key)


def test_placeholders_can_have_any_name():
    entries = {"a": "{key} {self}"}
    assert Catalogue("en", entries, entries).text("a", key=1, **{"self": 2}) == "1 2"


def test_repeated_keys_are_an_error(tmp_path):
    path = tmp_path / "en.json"
    path.write_text('{"a": "A", "a": "B"}', encoding="utf-8")
    with pytest.raises(ValueError, match="a is repeated"):
        read_entries(path)


def test_texts_are_escaped_in_pages(app, client, monkeypatch):
    text = 'L\'a "x" <b>|c|</script>'
    values = {"t": lambda *_, **__: text, "texts": {"a.b": text}, "language": "en"}
    monkeypatch.setitem(app.template_context_processors, None, [lambda: values])
    page = client.get("/").get_data(as_text=True)
    assert 'title="L&#39;a &#34;x&#34; &lt;b&gt;|c|&lt;/script&gt;" aria-label="L&#39;a' in page
    assert "<b>" not in page
    content = re.search(r'<script type="application/json" id="texts">(.*?)</script>', page)
    assert content
    assert json.loads(content[1]) == {"a.b": text}


def test_texts_are_shown_in_the_language_of_the_catalogue():
    german = Catalogue("de", {"greeting": "Hallo {name}"}, ENGLISH)
    assert german.render(Text("greeting", name="A")) == "Hallo A"
    assert german.render(Japanese("間違い")) == "間違い"


def test_log_contains_the_default_language():
    text = Text("model.unavailable", provider="Example")
    assert str(UserError(text)) == str(text) == catalogue().text("model.unavailable", provider="Example")
    assert str(UserError(Japanese("間違い"))) == "間違い"
