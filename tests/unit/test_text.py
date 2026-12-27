from jl_teacher.text import clean_text


def test_clean_text():
    assert clean_text("  か\u3099く。\r\nはい\r\n ") == "がく。\nはい"
