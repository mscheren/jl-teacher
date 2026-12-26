"""Values that the Kotlin code shares with Python. Adapt the patterns if the Kotlin code is written differently."""

import re

from jl_teacher.config import PROJECT_ROOT, REASONING_EFFORTS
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
