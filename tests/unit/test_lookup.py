"""Search for a word: the model answers from the fakes, the definitions come from the shipped dictionary."""

import pytest

from jl_teacher.catalogue import Text
from jl_teacher.dictionary.definitions import DefinitionDictionary
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.schemas.lookup import Lookup
from jl_teacher.repository import sessions
from jl_teacher.repository.lookups import get_lookup
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.lookup import Dictionaries, NotFoundError, look_up, set_session_lookup
from tests.errors import raises
from tests.fakes import LOOKUP_RESULT, FakeDictionary, FakeLLMClient, lookup, lookup_word

ENGLISH = "A bar that serves food."


@pytest.fixture
def words():
    return FakeDictionary()


@pytest.fixture
def search(settings, words):
    """Searches with the given answers of the model, one per request."""

    def run(*answers):
        llm = FakeLLMClient({Lookup: iter(answers).__next__})
        return look_up(Assistant(llm, settings), Dictionaries(words, DefinitionDictionary()), "a bar")["entries"], llm

    return run


def test_definition_of_the_dictionary_and_of_the_model(search):
    (first, second), llm = search(lookup())
    assert (first["term"], first["reading"], first["parts_of_speech"]) == ("居酒屋", "いざかや", ["名詞"])
    assert (first["source"], first["page"], first["check"]) == ("wiktionary", "いざかや", "found")
    assert "酒場" in first["definitions"][0]
    assert first["example"] == "友達と居酒屋で飲みました。"
    assert (second["source"], second["page"], second["definitions"]) == ("model", "", ["好きな人を応援する活動。"])
    assert llm.kinds() == ["parse:Lookup"]


def test_description_is_sent_as_the_message_of_the_user(search):
    _, llm = search(lookup())
    assert llm.calls[0][1][1] == {"role": "user", "content": "a bar"}


def test_word_that_the_online_dictionary_does_not_know(search, words):
    words.words = {}
    [entry], _ = search(lookup(lookup_word()))
    assert (entry["check"], entry["parts_of_speech"], entry["source"]) == ("missing", [], "wiktionary")


def test_online_dictionary_is_asked_once_if_it_is_not_reachable(search, words):
    words.fail = True
    entries, _ = search(lookup())
    assert [entry["check"] for entry in entries] == ["unreachable"] * 2
    assert words.searched == ["居酒屋"]


def test_repeated_words_and_more_than_three_are_left_out(search):
    entries, _ = search(lookup(lookup_word(), lookup_word(term="酒場", reading="さかば"), lookup_word()))
    assert [entry["term"] for entry in entries] == ["居酒屋", "酒場"]
    others = [lookup_word(term=term, reading="ア", definition="説明です。") for term in ("甲乙", "丙丁", "戊己")]
    entries, _ = search(lookup(lookup_word(), lookup_word(), *others))
    assert [entry["term"] for entry in entries] == ["居酒屋", "甲乙"]


@pytest.mark.parametrize("example", [ENGLISH, "居酒屋 means bar です。", ""])
def test_example_in_another_language_is_left_out(search, example):
    [entry], _ = search(lookup(lookup_word(example=example)))
    assert entry["example"] == ""


UNUSABLE_WORDS = [
    {"term": "izakaya"},
    {"term": ""},
    {"term": "居酒屋 (Japanese bar)"},
    {"term": "推し活", "reading": "おしかつ", "definition": "ＴＯ ＧＯ ＯＵＴ という意味。"},
    {"reading": "izakaya"},
    {"reading": ""},
    {"term": "推し活", "reading": "おしかつ", "definition": ENGLISH},
    {"term": "推し活", "reading": "おしかつ", "definition": "好きな idol を応援する活動。"},
    {"term": "推し活", "reading": "おしかつ", "definition": ""},
]


@pytest.mark.parametrize("values", UNUSABLE_WORDS)
def test_unusable_word_is_requested_again(search, values):
    entries, llm = search(lookup(lookup_word(**values)), lookup())
    assert [entry["term"] for entry in entries] == ["居酒屋", "推し活"]
    assert [message["role"] for message in llm.calls[1][1]] == ["system", "user", "assistant", "user"]


@pytest.mark.parametrize("values", UNUSABLE_WORDS)
def test_two_unusable_answers_are_an_error(search, values):
    with raises(LLMError, "dictionary.not_usable"):
        search(*[lookup(lookup_word(**values))] * 2)


def test_understood_description_without_words_is_requested_again(search):
    entries, _ = search(Lookup(is_understood=True, entries=[]), lookup())
    assert len(entries) == 2


def test_further_word_is_used_if_the_second_answer_is_not_better(search):
    answer = lookup(lookup_word(term="bar"), lookup_word())
    entries, llm = search(answer, Lookup(is_understood=False, entries=[]))
    assert [entry["term"] for entry in entries] == ["居酒屋"]
    assert len(llm.calls) == 2


def test_failure_of_the_second_request(settings, words):
    def answers(first):
        yield first
        raise LLMError(Text("model.unavailable", provider="Example"))

    def run(first):
        llm = FakeLLMClient({Lookup: answers(first).__next__})
        return look_up(Assistant(llm, settings), Dictionaries(words, DefinitionDictionary()), "a bar")["entries"]

    assert len(run(lookup(lookup_word(term="bar"), lookup_word()))) == 1
    with raises(LLMError, "model.unavailable"):
        run(lookup(lookup_word(term="bar")))


def test_description_without_a_meaning(search):
    with pytest.raises(NotFoundError):
        search(Lookup(is_understood=False, entries=[]))


def test_only_the_first_search_of_a_session_is_stored(conn):
    session_id = sessions.create_session(conn, Kind.DICTIONARY)
    assert set_session_lookup(conn, session_id, "a bar", LOOKUP_RESULT)
    assert not set_session_lookup(conn, session_id, "other", LOOKUP_RESULT)
    assert get_lookup(conn, session_id) == {"query": "a bar", "result": LOOKUP_RESULT}
    session = sessions.get_session(conn, session_id)
    assert session is not None and (session["name"], session["name_source"]) == ("居酒屋", "inferred")
