"""JotobaClient against a mocked HTTP transport (no network)."""

import json

import httpx2
import pytest

from jl_teacher.config import Settings
from jl_teacher.dictionary.client import BATCH_SIZE, SEARCH_PATH, WORD_PATH, DictionaryError, JotobaClient
from jl_teacher.dictionary.words import WordEntry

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
    return JotobaClient(Settings(llm_api_key="k", **settings), transport=transport)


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


def _word(kana, kanji=None, *parts_of_speech):
    senses = [
        {"glosses": ["translation"], "pos": list(parts_of_speech), "language": "English"},
        {"pos": ["Conjunction"]},
    ]
    return {"reading": {"kana": kana, "kanji": kanji, "furigana": None}, "common": True, "senses": senses}


NOUN = {"Noun": "Normal"}
SKILL = [_word("じょうず", "上手", {"Adjective": "Na"}, NOUN), _word("うわて", "上手", NOUN), _word("うまい", "上手い")]


@pytest.mark.parametrize(
    ("answer", "spelling", "reading", "expected"),
    [
        (SKILL, "上手", "じょうず", WordEntry("上手", "じょうず", ["形容動詞", "名詞"])),
        (SKILL, "上手", "うわて", WordEntry("上手", "うわて", ["名詞"])),
        (SKILL, "上手", "しょうず", WordEntry("上手", "じょうず", ["形容動詞", "名詞"])),
        ([_word("こもれび", "木漏れ日", NOUN)], "木洩れ日", "こもれび", WordEntry("木漏れ日", "こもれび", ["名詞"])),
        (
            [_word("もったいない", "勿体ない")],
            "もったいない",
            "もったいない",
            WordEntry("勿体ない", "もったいない", []),
        ),
        ([_word("コンビニ")], "コンビニ", "こんびに", WordEntry("コンビニ", "コンビニ", [])),
        ([_word("かさ", "傘", NOUN)], "傘を差す", "かさをさす", None),
        ([_word("はし", "橋", NOUN)], "箸", "はし", None),
        ([], "推し活", "おしかつ", None),
    ],
)
def test_find_word(answer, spelling, reading, expected):
    requests: list[dict] = []

    def handler(request):
        requests.append({"path": request.url.path, **json.loads(request.content)})
        return httpx2.Response(200, json={"kanji": [], "words": answer})

    assert _client(handler).find_word(spelling, reading) == expected
    assert requests == [{"path": WORD_PATH, "query": spelling, "language": "English", "no_english": False}]


@pytest.mark.parametrize(
    ("part_of_speech", "expected"),
    [
        ("Expr", ["表現"]),
        ({"Verb": {"Godan": "Ru"}}, ["動詞"]),
        ({"Adjective": "Keiyoushi"}, ["形容詞"]),
        ({"Adjective": "PreNoun"}, ["連体詞"]),
        ("Unclassified", []),
        ({}, []),
    ],
)
def test_parts_of_speech_are_japanese(part_of_speech, expected):
    client = _client(lambda _request: httpx2.Response(200, json={"words": [_word("ご", "語", part_of_speech)]}))
    word = client.find_word("語", "ご")
    assert word and word.parts_of_speech == expected


@pytest.mark.parametrize("answer", [httpx2.Response(500), httpx2.Response(200, json={"kanji": []})])
def test_find_word_raises_on_bad_responses(answer):
    with pytest.raises(DictionaryError):
        _client(lambda _request: answer).find_word("語", "ご")
