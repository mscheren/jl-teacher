"""The language policy decides about prompts and checks"""

from dataclasses import replace

import pytest

from jl_teacher.catalogue import Text, catalogue
from jl_teacher.levels import DEFAULT_LEVEL, PROFILES
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.language import JAPANESE, LanguagePolicy, interface_language, is_plausible
from jl_teacher.llm.schemas.correction import Correction
from jl_teacher.llm.templates import render_prompt
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.correction import correct_text
from jl_teacher.services.questions import QUESTIONS
from tests.errors import raises
from tests.fakes import LEARNER_TEXT, FakeLLMClient, correction

ENGLISH = interface_language()
ENGLISH_ANSWER = "Because it is a destination."


@pytest.mark.parametrize(
    ("code", "text", "is_accepted"),
    [
        ("en", ENGLISH_ANSWER, True),
        ("en", "「に」 marks the destination of a movement.", True),
        ("en", "いきます。", True),
        ("en", "「に」は移動の目的地を表す助詞なので、ここで使います。", False),
        ("en", " ", False),
        ("zh", "“食べる”的意思是吃，是日语中非常常用的动词。", True),
        ("zh", "区别助词は和が的用法，は表示主题，が表示主语。", True),
        ("zh", ENGLISH_ANSWER, False),
        ("zh", "表示要去的地方时用助词に，例如学校に行くです。", True),
        ("ko", "'に'는 이동의 목적지를 나타내는 조사입니다.", True),
        ("ko", ENGLISH_ANSWER, False),
    ],
)
def test_obviously_wrong_language_is_recognized(code, text, is_accepted):
    assert is_plausible(code, text) is is_accepted


def _in_english() -> Correction:
    """A correct answer whose explanations are in English."""
    answer = correction()
    edits = [edit.model_copy(update={"explanation": "A particle is missing."}) for edit in answer.edits]
    return answer.model_copy(update={"edits": edits, "summary": "Particles were corrected."})


def test_explanations_follow_the_policy(settings):
    llm = FakeLLMClient({Correction: _in_english})
    assistant = Assistant(llm, settings)
    assistant.languages = replace(assistant.languages, explanation=ENGLISH)
    assert correct_text(assistant, LEARNER_TEXT)["summary"] == "Particles were corrected."
    (_, (system, _)), *others = llm.calls
    assert "explanation and summary only in English" in system["content"]
    assert not others


def _deliver(kind: Kind) -> list[str]:
    policy = LanguagePolicy(explanation=ENGLISH)
    return list(QUESTIONS[kind].deliver(lambda: iter([ENGLISH_ANSWER]), policy))


def test_answers_about_a_correction_follow_the_policy():
    assert _deliver(Kind.CORRECTION) == [ENGLISH_ANSWER]
    prompt = render_prompt(
        QUESTIONS[Kind.CORRECTION].prompt,
        correction="{}",
        level=PROFILES[DEFAULT_LEVEL],
        languages=LanguagePolicy(explanation=ENGLISH),
    )
    assert "Answer only in English" in prompt
    assert "Use simple English." in prompt


def test_answers_about_a_word_follow_the_policy():
    assert _deliver(Kind.DICTIONARY) == [ENGLISH_ANSWER]
    with raises(LLMError, "model.wrong_language"):
        list(QUESTIONS[Kind.DICTIONARY].deliver(lambda: iter(["酒場です。", ENGLISH_ANSWER]), LanguagePolicy()))


@pytest.mark.parametrize("name", ["kanji/recognize", "kanji/title"])
def test_titles_follow_the_policy(name):
    assert "short Japanese title" in render_prompt(name, languages=LanguagePolicy(interface=JAPANESE))


@pytest.mark.parametrize(("language", "name"), [("en", "English"), ("de", "German")])
def test_titles_and_learning_focus_have_the_language_of_the_interface(settings, language, name):
    languages = Assistant(FakeLLMClient(), replace(settings, language=language)).languages
    assert (languages.interface.name, languages.explanation, languages.japanese) == (name, JAPANESE, JAPANESE)


@pytest.mark.parametrize("prompt", ["correction/question", "lookup/question", "kanji/question"])
@pytest.mark.parametrize("code", ["de", "ja"])
def test_answers_address_the_learner_like_the_interface(prompt, code):
    language = interface_language(code)
    assert language.address == catalogue(code).render(Text("language.prompt_address"))
    data = {"correction": "{}", "lookup": "{}", "recognition": "{}"}
    languages = LanguagePolicy(explanation=language)
    assert language.address in render_prompt(prompt, level=PROFILES["N4"], languages=languages, **data)
