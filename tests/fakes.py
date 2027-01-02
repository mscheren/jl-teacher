"""Test doubles: deterministic offline LLM, dictionary and speech clients with sample answers."""

import io
import json
import re
import wave
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any, TypeVar

from pydantic import BaseModel

from jl_teacher.audio import Recording
from jl_teacher.catalogue import Text, catalogue
from jl_teacher.config import ModelOptions, Settings
from jl_teacher.dictionary.client import DictionaryEntry, DictionaryError
from jl_teacher.dictionary.words import WordEntry
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.messages import Messages
from jl_teacher.llm.schemas.conversation import ConversationTurn
from jl_teacher.llm.schemas.correction import Correction, Edit
from jl_teacher.llm.schemas.focus import LearningFocus, LearningPoint
from jl_teacher.llm.schemas.impression import PhotoReading
from jl_teacher.llm.schemas.kanji import KanjiInfo, KanjiRecognition, Line, Segment, SessionTitle
from jl_teacher.llm.schemas.lookup import Lookup, Word
from jl_teacher.llm.schemas.suggestions import AnswerSuggestions, SuggestedAnswer
from jl_teacher.llm.schemas.summary import ConversationSummary, PhraseCorrection, UsefulExpression
from jl_teacher.repository.focus import FocusPoint
from jl_teacher.repository.lookups import LookupResult
from jl_teacher.repository.messages import AskedHelp
from jl_teacher.repository.summaries import SummaryResult
from jl_teacher.speech.synthesis import SpeechError

T = TypeVar("T", bound=BaseModel)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 32
UNAVAILABLE_TEXT = Text("model.unavailable", provider="Gemini")
UNAVAILABLE = str(UNAVAILABLE_TEXT)


def kanji_recognition() -> KanjiRecognition:
    """日本語を勉強します。 with two lines and dictionary entries (one Kanji deliberately missing)."""
    return KanjiRecognition(
        contains_japanese_kanji=True,
        title="Studying Japanese",
        lines=[
            Line(
                segments=[
                    Segment(text="日本語", reading="にほんご"),
                    Segment(text="を", reading="ヲ"),
                    Segment(text="勉強", reading="ベンキョウ"),
                    Segment(text="します", reading="シマス"),
                    Segment(text="。", reading=""),
                ]
            ),
            Line(segments=[Segment(text="  ", reading="")]),
        ],
        kanji=[
            KanjiInfo(character="日", meanings=["day", "sun", " "], onyomi=["にち", "ジツ"], kunyomi=["ひ"], nanori=[]),
            KanjiInfo(character="本", meanings=["book"], onyomi=["ホン"], kunyomi=["もと"], nanori=[]),
            KanjiInfo(character="本", meanings=["duplicate"], onyomi=[], kunyomi=[], nanori=[]),
            KanjiInfo(character="語", meanings=["word"], onyomi=["ゴ"], kunyomi=["かた.る"], nanori=[]),
            KanjiInfo(character="勉", meanings=["exertion"], onyomi=["ベン"], kunyomi=[], nanori=[]),
            KanjiInfo(character="東", meanings=["east"], onyomi=["トウ"], kunyomi=["ひがし"], nanori=[]),
        ],
    )


def no_kanji_recognition() -> KanjiRecognition:
    """A photo without Japanese text."""
    return KanjiRecognition(contains_japanese_kanji=False, title="A blue square", lines=[], kanji=[])


LEARNER_TEXT = "昨日学校行かないでした。\n犬を持っています。"
# Long enough to be shown at once
FIRST_PIECE = "この「駅」という漢字は、電車やバスに乗ったり、おりたりする場所を表すときに使われる漢字です。"
STREAMED_ANSWER = f"{FIRST_PIECE} とても よく 使います。"
JAPANESE_ANSWER = "移動の目的地には「に」を使います。"


def correction() -> Correction:
    """LEARNER_TEXT with a missing particle, a wrong verb form and an unnatural expression."""
    return Correction(
        is_japanese=True,
        intended_meaning="昨日、学校に行きませんでした。犬を飼っています。",
        corrected_text="昨日学校に行きませんでした。\n犬を飼っています。",
        edits=[
            Edit(original="学校", corrected="学校に", kind="error", explanation="目的地には「に」を使います。"),
            Edit(
                original="行かないでした",
                corrected="行きませんでした",
                kind="error",
                explanation="過去の否定の形です。",
            ),
            Edit(
                original="持っています",
                corrected="飼っています",
                kind="suggestion",
                explanation="動物には「飼う」を使います。",
            ),
        ],
        summary="助詞と動詞の形を直しました。",
    )


def clean_correction(text: str) -> Correction:
    """A text without mistakes."""
    return Correction(is_japanese=True, intended_meaning=text, corrected_text=text, edits=[], summary="")


def not_japanese() -> Correction:
    """A text that cannot be interpreted as Japanese."""
    return Correction(is_japanese=False, intended_meaning="", corrected_text="", edits=[], summary="")


PARTNER_REPLY = "はい、ご注文は何になさいますか。"


def conversation_turn(**values: Any) -> ConversationTurn:
    """The staff of a ramen shop takes an order. `values` replace single fields."""
    fields = {
        "understood": True,
        "scenario": "ラーメン屋で食事する",
        "learner_role": "客",
        "partner_role": "店員",
        "reply": PARTNER_REPLY,
    }
    return ConversationTurn(**(fields | values))


SUGGESTED = ["ラーメンを一つお願いします。", "ラーメンを一つください。", "ラーメンにします。"]
ASKED: AskedHelp = {"kind": "describe", "wish": "One ramen, please", "suggestions": SUGGESTED, "chosen": 1}


def answer_suggestions(*sentences: str, note: str = "丁寧な言い方です。", understood: bool = True) -> AnswerSuggestions:
    """The given sentences, by default SUGGESTED."""
    items = [SuggestedAnswer(sentence=sentence, note=note) for sentence in sentences or SUGGESTED]
    return AnswerSuggestions(understood=understood, suggestions=items if understood else [])


def lookup_word(**values: Any) -> Word:
    """居酒屋, the best word of `lookup()`. `values` replace single fields."""
    fields = {
        "term": "居酒屋",
        "reading": "いざかや",
        "definition": "お酒と料理を出す店。",
        "example": "友達と居酒屋で飲みました。",
    }
    return Word(**(fields | values))


def lookup(*words: Word) -> Lookup:
    """The given words. By default 居酒屋, which has a definition, and 推し活, which has none in the Wiktionary."""
    other = lookup_word(
        term="推し活", reading="おしかつ", definition="好きな人を応援する活動。", example="週末は推し活をします。"
    )
    return Lookup(is_understood=True, entries=list(words) or [lookup_word(), other])


def photo_reading(**values: Any) -> PhotoReading:
    """A poster. `values` replace single fields."""
    fields = {
        "lines": ["なつまつり", "8月3日"],
        "title": "夏祭りのポスター",
        "content": "夏祭りのお知らせです。",
    }
    return PhotoReading(**(fields | values))


SUMMARY_RESULT: SummaryResult = {
    "overview": "店でラーメンを注文しました。",
    "corrections": [
        {"category": "grammar", "quote": "駅に会う", "better": "駅で会う", "explanation": "場所は「で」です。"}
    ],
    "expressions": [{"phrase": "お会計をお願いします。", "usage": "店でお金を払う時に使います。"}],
    "is_partial": False,
    "is_flawless": False,
}


def phrase_correction(**values: Any) -> PhraseCorrection:
    """The correction of `SUMMARY_RESULT`. `values` replace single fields."""
    fields = {**SUMMARY_RESULT["corrections"][0], "sounds_same": False}
    return PhraseCorrection(**(fields | values))


def useful_expression(**values: Any) -> UsefulExpression:
    """The expression of `SUMMARY_RESULT`. `values` replace single fields."""
    fields = {**SUMMARY_RESULT["expressions"][0], "said_by": "learner_role"}
    return UsefulExpression(**(fields | values))


def conversation_summary(**values: Any) -> ConversationSummary:
    """The answer of the model that leads to `SUMMARY_RESULT`. `values` replace single fields."""
    fields = {
        "overview": SUMMARY_RESULT["overview"],
        "corrections": [phrase_correction()],
        "expressions": [useful_expression()],
    }
    return ConversationSummary(**(fields | values))


LOOKUP_RESULT: LookupResult = {
    "entries": [
        {
            "term": "居酒屋",
            "reading": "いざかや",
            "parts_of_speech": ["名詞"],
            "definitions": ["酒を飲ませる店。", "第二の意味。"],
            "source": "wiktionary",
            "page": "居酒屋",
            "check": "found",
            "example": "友達と居酒屋で飲みました。",
        }
    ]
}


def learning_focus(*sessions: int) -> LearningFocus:
    """Two points. The numbers of the sessions are only right if the test gives them."""
    return LearningFocus(
        title="Particles and past forms",
        notification="Practise に for destinations and the negative past today.",
        points=[
            LearningPoint(
                topic="Particle に",
                reason="You wrote 学校行く without a particle.",
                example="毎日学校に行きます。",
                exercise="Write three sentences about places you go to.",
                sessions=list(sessions),
            ),
            LearningPoint(
                topic="Negative past",
                reason="You wrote 行かないでした.",
                example="昨日は行きませんでした。",
                exercise="Say what you did not do yesterday.",
                sessions=[],
            ),
        ],
        words=[],
        impressions=[],
    )


class FakeLLMClient:
    """Deterministic offline client. Records every call as (kind, messages) in `calls`."""

    def __init__(
        self,
        responses: dict[type[BaseModel], Callable[[], BaseModel]] | None = None,
        stream_text: str = STREAMED_ANSWER,
        fail: set[str] | None = None,
    ):
        self.responses: dict[type[BaseModel], Callable[[], BaseModel]] = {
            KanjiRecognition: kanji_recognition,
            Correction: correction,
            ConversationTurn: conversation_turn,
            LearningFocus: learning_focus,
            Lookup: lookup,
            ConversationSummary: conversation_summary,
            PhotoReading: photo_reading,
            AnswerSuggestions: answer_suggestions,
            SessionTitle: lambda: SessionTitle(title='"Kanji questions"'),
        }
        self.responses.update(responses or {})
        self.stream_text = stream_text
        self.fail = fail or set()  # schema names or "stream" that raise LLMError
        self.calls: list[tuple[str, Messages]] = []

    def parse(
        self, model: str, messages: Messages, schema: type[T], effort: str | None, *, temperature: float = 0
    ) -> T:
        self.calls.append((f"parse:{schema.__name__}", messages))
        if schema.__name__ in self.fail:
            raise LLMError(UNAVAILABLE_TEXT)
        result = self.responses[schema]()
        assert isinstance(result, schema)
        return result

    def stream(self, model: str, messages: Messages, effort: str | None) -> Iterator[str]:
        self.calls.append(("stream", messages))
        if "stream" in self.fail:
            raise LLMError(UNAVAILABLE_TEXT)
        yield from re.findall(r"\S+\s*", self.stream_text)

    def kinds(self) -> list[str]:
        """The kinds of all recorded calls, e.g. ["parse:KanjiRecognition", "stream"]."""
        return [kind for kind, _ in self.calls]


def dictionary_entries() -> dict[str, DictionaryEntry]:
    """Entries for 日 and 本 only: 語 and 勉 fall back to the model, 強 has no data in either source."""
    return {
        "日": DictionaryEntry(meanings=["day", "sun"], onyomi=["ニチ", "ジツ"], kunyomi=["ひ", "-び", "-か"]),
        "本": DictionaryEntry(meanings=["book", "present"], onyomi=["ホン"], kunyomi=["もと"]),
    }


WORDS = [
    WordEntry("居酒屋", "いざかや", ["名詞"]),
    WordEntry("酒場", "さかば", ["名詞"]),
    WordEntry("推し活", "おしかつ", ["名詞", "動詞"]),
]


class FakeDictionary:
    """Offline dictionary. Records the Kanji in `calls`, the words in `searched`. `fail=True` raises DictionaryError."""

    def __init__(self, entries: dict[str, DictionaryEntry] | None = None, fail: bool = False):
        self.entries = dictionary_entries() if entries is None else entries
        self.words = {word.spelling: word for word in WORDS}
        self.fail = fail
        self.calls: list[list[str]] = []
        self.searched: list[str] = []

    def lookup(self, chars: list[str]) -> dict[str, DictionaryEntry]:
        self.calls.append(chars)
        if self.fail:
            raise DictionaryError("The dictionary (Jotoba) is not reachable.")
        return {char: self.entries[char] for char in chars if char in self.entries}

    def find_word(self, spelling: str, reading: str) -> WordEntry | None:
        self.searched.append(spelling)
        if self.fail:
            raise DictionaryError("The dictionary (Jotoba) is not reachable.")
        word = self.words.get(spelling)
        return word if word and word.reading == reading else None


def silence(seconds: float) -> bytes:
    """A WAV file. Browsers play it although the app serves it as MP3, because they detect the format."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(bytes(int(8000 * seconds) * 2))
    return buffer.getvalue()


class FakeSynthesizer:
    """Speaks silence. Records every request as (text, voice) in `calls`; `fail=True` raises SpeechError."""

    def __init__(self, seconds: float = 30, fail: bool = False):
        self.seconds = seconds
        self.fail = fail
        self.calls: list[tuple[str, str]] = []
        self.rates: list[int] = []

    def synthesize(self, text: str, voice: str, rate: int = 0) -> bytes:
        self.calls.append((text, voice))
        self.rates.append(rate)
        if self.fail:
            raise SpeechError(Text("voice.unavailable"))
        return silence(self.seconds)


SPOKEN_TEXT = "ラーメンを1つください。"


class FakeTranscriber:
    """Hears `text` in every recording. Records the recordings in `calls`; `fail=True` raises LLMError."""

    def __init__(self, text: str = SPOKEN_TEXT, fail: bool = False):
        self.text = text
        self.fail = fail
        self.calls: list[Recording] = []

    def transcribe(self, recording: Recording) -> str:
        self.calls.append(recording)
        if self.fail:
            raise LLMError(UNAVAILABLE_TEXT)
        return self.text


class FakeVault:
    """Secrets in a dictionary. `fail` raises an error in every method, like a Java exception."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.fail = False

    def _check(self) -> None:
        if self.fail:
            raise RuntimeError("java.security.ProviderException")

    def get(self, name: str) -> str | None:
        self._check()
        return self.values.get(name)

    def set(self, name: str, value: str) -> None:
        self._check()
        self.values[name] = value

    def delete(self, name: str) -> None:
        self._check()
        self.values.pop(name, None)


class FakeAlerts:
    """Alarms and notifications of Android. `fail` raises an error in every method, like a Java exception."""

    def __init__(self) -> None:
        self.events: list[tuple[int, bool]] = []
        self.is_exact = False
        self.shown: list[tuple[int, str, str, bool]] = []
        self.found = ["battery", "exact", "notifications"]
        self.questions = 0
        self.opened: list[str] = []
        self.fail = False

    def _check(self) -> None:
        if self.fail:
            raise RuntimeError("java.lang.SecurityException")

    def schedule(self, events: str, is_exact: bool) -> None:
        self._check()
        self.events = [(time, can_wait) for time, can_wait in json.loads(events)]
        self.is_exact = is_exact

    def show(self, report_id: int, title: str, text: str, is_public: bool) -> None:
        self._check()
        self.shown.append((report_id, title, text, is_public))

    def problems(self) -> list[str]:
        self._check()
        return self.found

    def ask(self) -> None:
        self._check()
        self.questions += 1

    def open(self, problem: str) -> None:
        self._check()
        self.opened.append(problem)


def with_models(settings: Settings, **functions: dict[str, Any]) -> Settings:
    """The settings with other options for some functions, for example `chat={"model": "m"}`."""
    models: dict[Any, ModelOptions] = dict(settings.models)
    for name, options in functions.items():
        models[name] = models[name]._replace(**options)
    return replace(settings, models=models)


class FakeShell:
    """The functions of Android."""

    def __init__(self):
        self.vault = FakeVault()
        self.alerts = FakeAlerts()
        self.pages: list[str] = []  # opened in the browser
        self.phone_language = "en"

    def language(self) -> str:
        return self.phone_language

    def version(self) -> str:
        return "9.8.7"

    def browse(self, url: str) -> None:
        self.pages.append(url)


class MemoryStorage:
    """Cloud storage in memory. Several devices share it by using the same `files`."""

    id = "memory"

    def __init__(self, files: dict[str, bytes] | None = None):
        self.files = {} if files is None else files

    def check(self) -> None:
        """See CloudStorage."""

    def list(self) -> set[str]:
        """See CloudStorage."""
        return set(self.files)

    def read(self, name: str, max_bytes: int) -> bytes | None:
        """See CloudStorage."""
        data = self.files.get(name)
        return data if data is not None and len(data) <= max_bytes else None

    def write(self, name: str, data: bytes) -> None:
        """See CloudStorage."""
        self.files[name] = data

    def delete(self, name: str) -> None:
        """See CloudStorage."""
        self.files.pop(name, None)


POINT: FocusPoint = {
    "topic": "Particle に",
    "reason": "You left it out.",
    "example": "学校に行きます。",
    "exercise": "",
    "solution": "",
    "sessions": [],
}


def without_uids(points: list[FocusPoint]) -> list[dict[str, Any]]:
    """The points of a report as the model or the local summary wrote them."""
    return [{key: value for key, value in point.items() if key != "uid"} for point in points]


def review_text(topics: str) -> str:
    """The notification without a usable text of the model."""
    return catalogue("en").render(Text("focus.review", topics=topics))
