from jl_teacher.images import validate_image
from jl_teacher.llm.assistant import Assistant
from jl_teacher.llm.schemas.kanji import KanjiInfo, KanjiRecognition, Line, Segment
from jl_teacher.repository import renders, sessions
from jl_teacher.repository.sessions import Kind
from jl_teacher.services.recognition import NO_KANJI_MESSAGE, normalize, recognize_image, set_session_render
from tests.fakes import JPEG, PNG, FakeDictionary, FakeLLMClient, kanji_recognition, no_kanji_recognition


def test_normalize_kanji_result():
    result = normalize(kanji_recognition())
    assert result["status"] == "kanji"
    assert result["title"] == "日本語を勉強します。"  # transcribed text, not the model title
    # empty segments and lines are dropped, readings forced to Katakana
    assert result["lines"] == [
        [
            {"text": "日本語", "reading": "ニホンゴ"},
            {"text": "を", "reading": "ヲ"},
            {"text": "勉強", "reading": "ベンキョウ"},
            {"text": "します", "reading": "シマス"},
            {"text": "。", "reading": ""},
        ]
    ]
    # only Kanji that occur in the text, first entry wins, empty values dropped, on'yomi in Katakana
    assert list(result["kanji"]) == ["日", "本", "語", "勉"]
    assert result["kanji"]["日"] == {
        "meanings": ["day", "sun"],
        "onyomi": ["ニチ", "ジツ"],
        "kunyomi": ["ひ"],
        "nanori": [],
    }
    assert result["kanji"]["本"]["meanings"] == ["book"]


def test_normalize_no_kanji_when_model_says_so():
    assert normalize(no_kanji_recognition()) == {
        "status": "no_kanji",
        "message": NO_KANJI_MESSAGE,
        "title": "A blue square",
    }


def test_normalize_no_kanji_when_text_has_no_kanji_despite_model_flag():
    recognition = KanjiRecognition(
        contains_japanese_kanji=True,
        title="Kana",
        kanji=[],
        lines=[Line(segments=[Segment(text="ひらがな", reading="ヒラガナ")])],
    )
    result = normalize(recognition)
    assert result["status"] == "no_kanji"
    assert result["message"] == "No Kanji found."


def test_recognize_image_sends_system_prompt_and_image(settings):
    llm = FakeLLMClient()
    result = recognize_image(Assistant(llm, settings), FakeDictionary(), validate_image(PNG, settings.max_upload_bytes))
    assert result["lines"] == normalize(kanji_recognition())["lines"]
    assert result["kanji"]["日"]["source"] == "dictionary"
    _, messages = llm.calls[0]
    assert messages[0]["role"] == "system"
    assert messages[1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")


def test_set_session_render_stores_render_and_name(conn, settings):
    llm = FakeLLMClient()
    session_id = sessions.create_session(conn, Kind.KANJI)
    image = validate_image(PNG, settings.max_upload_bytes)
    assert set_session_render(conn, Assistant(llm, settings), FakeDictionary(), session_id, image)
    render = renders.get_render(conn, session_id)
    assert render["sha256"] == image.sha256
    assert render["result"]["status"] == "kanji"
    assert sessions.get_session(conn, session_id)["name"] == "日本語を勉強します。"


def test_same_image_in_same_session_keeps_render(conn, settings):
    llm = FakeLLMClient()
    session_id = sessions.create_session(conn, Kind.KANJI)
    image = validate_image(PNG, settings.max_upload_bytes)
    set_session_render(conn, Assistant(llm, settings), FakeDictionary(), session_id, image)
    image_id = renders.get_render(conn, session_id)["image_id"]
    assert not set_session_render(conn, Assistant(llm, settings), FakeDictionary(), session_id, image)
    assert renders.get_render(conn, session_id)["image_id"] == image_id
    assert llm.kinds() == ["parse:KanjiRecognition"]


def test_same_image_in_other_session_is_recognized_again(conn, settings):
    llm = FakeLLMClient()
    image = validate_image(PNG, settings.max_upload_bytes)
    for _ in range(2):
        assert set_session_render(
            conn, Assistant(llm, settings), FakeDictionary(), sessions.create_session(conn, Kind.KANJI), image
        )
    assert llm.kinds() == ["parse:KanjiRecognition", "parse:KanjiRecognition"]


def test_different_image_in_same_session_is_recognized(conn, settings):
    llm = FakeLLMClient()
    session_id = sessions.create_session(conn, Kind.KANJI)
    set_session_render(
        conn, Assistant(llm, settings), FakeDictionary(), session_id, validate_image(PNG, settings.max_upload_bytes)
    )
    assert set_session_render(
        conn, Assistant(llm, settings), FakeDictionary(), session_id, validate_image(JPEG, settings.max_upload_bytes)
    )
    assert len(llm.calls) == 2


def test_normalize_drops_malformed_readings():
    recognition = kanji_recognition()
    recognition.kanji[0] = KanjiInfo(
        character="日",
        meanings=["day"],
        onyomi=["にち", "ニチ", "nichi", "ジツ"],
        kunyomi=["ひ", "し強い.る", "-び", "か"],
        nanori=["あき", "ア"],
    )
    info = normalize(recognition)["kanji"]["日"]
    assert info == {"meanings": ["day"], "onyomi": ["ニチ", "ジツ"], "kunyomi": ["ひ", "-び", "か"], "nanori": ["あき"]}
