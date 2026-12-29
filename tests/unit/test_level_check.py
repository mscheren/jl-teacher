import pytest

from jl_teacher.levels import PROFILES
from jl_teacher.llm.language import language_policy
from jl_teacher.services.level_check import usable_translation


@pytest.mark.parametrize(
    ("language", "text", "is_usable"),
    [
        ("en", " I eat fish. ", True),
        ("en", "魚を食べます。", False),
        ("zh", "我吃鱼。", True),
        ("zh", "I eat fish.", False),
        ("ko", "생선을 먹어요.", True),
        ("ko", "I eat fish.", False),
    ],
)
def test_translation_in_the_language_of_the_interface(language, text, is_usable):
    languages = language_policy(PROFILES["N5"], language)
    assert usable_translation(languages, text) == (text.strip() if is_usable else "")
