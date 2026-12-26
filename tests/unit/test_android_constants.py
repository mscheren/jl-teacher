"""Values that the Kotlin code shares with Python. Adapt the patterns if the Kotlin code is written differently."""

import re

from jl_teacher.config import PROJECT_ROOT, REASONING_EFFORTS, settings_from_mapping
from jl_teacher.mobile import SETTINGS_URL
from jl_teacher.web.common import ACCESS_COOKIE

KOTLIN = PROJECT_ROOT / "android/app/src/main/java/dev/jlteacher/app"


def _find(file: str, pattern: str) -> str:
    match = re.search(pattern, (KOTLIN / file).read_text(encoding="utf-8"))
    assert match, f"{pattern} not found in {file}"
    return match[1]


def test_access_cookie():
    assert _find("PythonServer.kt", r'val cookie get\(\) = "(\w+)=') == ACCESS_COOKIE


def test_export_path(app):
    path = _find("SessionExport.kt", r'PATH = "(.+)"')
    assert [rule.endpoint for rule in app.url_map.iter_rules() if rule.rule == path] == ["transfer.export_file"]


def test_settings_address():
    assert _find("MainActivity.kt", r'SETTINGS_URL = "(.+)"') == SETTINGS_URL


def test_reasoning_efforts():
    assert tuple(re.findall(r'"(\w+)"', _find("SettingsStore.kt", r"EFFORTS = listOf\((.+)\)"))) == REASONING_EFFORTS


def test_functions_with_a_model_and_an_effort():
    """The names that SettingsStore.kt puts together are settings of the Python app."""
    functions = re.findall(r'"(\w+)"', _find("SettingsStore.kt", r"FUNCTIONS = listOf\((.+)\)"))
    values = {"GEMINI_API_KEY": "key"}
    values |= {_find("SettingsStore.kt", r'"(GEMINI_MODEL_)\$it"') + name: "other" for name in functions}
    values |= {_find("SettingsStore.kt", r'"(REASONING_EFFORT_)\$it"') + name: "" for name in functions}
    settings = settings_from_mapping(values)
    efforts = {name: value for name, value in vars(settings).items() if name.startswith("reasoning_effort_")}
    models = {name: value for name, value in vars(settings).items() if name.startswith("model_")}
    assert set(efforts.values()) == {None}
    assert {name for name, value in models.items() if value != "other"} == {"model_transcription"}
