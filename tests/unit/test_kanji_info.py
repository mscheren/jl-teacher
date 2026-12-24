from jl_teacher.services.kanji_info import SOURCE_DICTIONARY, SOURCE_MODEL, add_dictionary_data
from jl_teacher.services.recognition import normalize
from tests.fakes import FakeDictionary, kanji_recognition, no_kanji_recognition


def test_dictionary_entries_replace_model_entries():
    dictionary = FakeDictionary()
    result = add_dictionary_data(normalize(kanji_recognition()), dictionary)
    assert dictionary.calls == [list("日本語勉強")]  # distinct Kanji in order of appearance
    assert result["kanji"]["日"] == {
        "meanings": ["day", "sun"],
        "onyomi": ["ニチ", "ジツ"],
        "kunyomi": ["ひ", "-び", "-か"],
        "nanori": [],
        "source": SOURCE_DICTIONARY,
    }
    assert result["kanji"]["語"]["source"] == SOURCE_MODEL  # not in the dictionary: model data
    assert result["kanji"]["語"]["kunyomi"] == ["かた.る"]
    assert "強" not in result["kanji"]  # neither source has it
    assert list(result["kanji"]) == ["日", "本", "語", "勉"]
    assert result["lines"] == normalize(kanji_recognition())["lines"]


def test_dictionary_failure_keeps_model_data():
    result = add_dictionary_data(normalize(kanji_recognition()), FakeDictionary(fail=True))
    assert {info["source"] for info in result["kanji"].values()} == {SOURCE_MODEL}
    assert result["kanji"]["日"]["onyomi"] == ["ニチ", "ジツ"]


def test_no_kanji_result_is_not_looked_up():
    dictionary = FakeDictionary()
    result = normalize(no_kanji_recognition())
    assert add_dictionary_data(result, dictionary) == result
    assert dictionary.calls == []
