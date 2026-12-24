"""JotobaClient against a mocked HTTP transport (no network)."""

import json

import httpx2
import pytest

from jl_teacher.config import Settings
from jl_teacher.dictionary.client import BATCH_SIZE, SEARCH_PATH, DictionaryError, JotobaClient

KANJI = "一二三四五六七八九十百千万円時日月火水木金土曜年週"


def _jotoba(requests: list[dict]):
    """Mock Jotoba: echoes every Kanji of the query (max. BATCH_SIZE), like the real API."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        requests.append({"path": request.url.path, "body": body, "agent": request.headers["User-Agent"]})
        kanji = [{"literal": char, "meanings": [f"m-{char}"], "onyomi": ["オン"]} for char in body["query"]]
        return httpx2.Response(200, json={"kanji": kanji[:BATCH_SIZE]})

    return httpx2.MockTransport(handler)


def _client(handler_or_transport, **settings) -> JotobaClient:
    transport = handler_or_transport
    if not isinstance(transport, httpx2.BaseTransport):
        transport = httpx2.MockTransport(handler_or_transport)
    return JotobaClient(Settings(gemini_api_key="k", **settings), transport=transport)


def test_lookup_batches_deduplicates_and_ignores_non_kanji():
    requests: list[dict] = []
    client = _client(_jotoba(requests))
    entries = client.lookup(list("日本語を" + KANJI + "日本。abc"))
    distinct = list(dict.fromkeys("日本語" + KANJI))
    assert list(entries) == distinct
    assert [len(r["body"]["query"]) for r in requests] == [10, 10, 7]
    assert requests[0] == {
        "path": SEARCH_PATH,
        "body": {"query": "日本語一二三四五六七", "language": "English", "no_english": False},
        "agent": "Japanese learning app (local use)",
    }


def test_lookup_respects_max_kanji():
    requests: list[dict] = []
    entries = _client(_jotoba(requests), dictionary_max_kanji=12).lookup(list(KANJI))
    assert list(entries) == list(KANJI[:12])
    assert len(requests) == 2


def test_lookup_without_kanji_sends_no_request():
    requests: list[dict] = []
    assert _client(_jotoba(requests)).lookup(list("ひらがな abc")) == {}
    assert requests == []


def test_entry_validation_and_missing_fields():
    def handler(_request):
        return httpx2.Response(
            200,
            json={
                "kanji": [
                    {"literal": "駅", "meanings": ["station", " "], "onyomi": ["エキ", "eki", "えき"]},
                    {
                        "literal": "強",
                        "meanings": ["strong"],
                        "onyomi": ["キョウ"],
                        "kunyomi": ["つよ.い", "し強い.る", "-び"],
                    },
                    {"literal": "東"},
                    {"literal": "外", "meanings": ["not queried"]},
                ]
            },
        )

    entries = _client(handler).lookup(list("駅強東"))
    assert entries["駅"].meanings == ["station"]
    assert entries["駅"].onyomi == ["エキ"]
    assert entries["駅"].kunyomi == []
    assert entries["強"].kunyomi == ["つよ.い", "-び"]
    assert entries["東"].meanings == [] and entries["東"].onyomi == []
    assert "外" not in entries


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(500, text="error"),
        httpx2.Response(400, json={"code": 400, "error": "BadRequest"}),
        httpx2.Response(200, text="<html>maintenance</html>"),
        httpx2.Response(200, json={"words": []}),
    ],
)
def test_lookup_raises_on_bad_responses(response):
    with pytest.raises(DictionaryError):
        _client(lambda _request: response).lookup(["日"])


def test_lookup_raises_on_network_error():
    def handler(request):
        raise httpx2.ConnectError("connection refused", request=request)

    with pytest.raises(DictionaryError, match="not reachable"):
        _client(handler).lookup(["日"])
