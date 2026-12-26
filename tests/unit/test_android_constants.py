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
    assert _find("MainActivity.kt", r'val cookie = "(\w+)=') == ACCESS_COOKIE


def test_settings_address():
    assert _find("MainActivity.kt", r'SETTINGS_URL = "(.+)"') == SETTINGS_URL


def test_reasoning_efforts():
    assert tuple(re.findall(r'"(\w+)"', _find("SettingsStore.kt", r"EFFORTS = listOf\((.+)\)"))) == REASONING_EFFORTS
