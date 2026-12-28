from jl_teacher.images import ImageData
from jl_teacher.llm.messages import history, user
from tests.fakes import PNG


def test_content_of_the_user():
    image = ImageData(PNG, "image/png")
    assert user("Hi") == {"role": "user", "content": "Hi"}
    assert user(["Before", image, "after"])["content"] == [
        {"type": "text", "text": "Before"},
        {"type": "image_url", "image_url": {"url": image.data_url()}},
        {"type": "text", "text": "after"},
    ]


def test_history_contains_only_the_text():
    stored = [
        {"id": 1, "role": "user", "content": "a", "image_ids": [2]},
        {"id": 2, "role": "assistant", "content": "b"},
    ]
    assert history(stored) == [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
