"""Values that the Kotlin code shares with Python. Adapt the patterns if the Kotlin code is written differently."""

import inspect
import re

import pytest

from jl_teacher import mobile
from jl_teacher.alerts import PROBLEMS, AlertPlatform
from jl_teacher.config import PROJECT_ROOT
from jl_teacher.shell import Shell, Vault
from jl_teacher.storage.oauth import AUTHORIZATION_URL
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


@pytest.mark.parametrize(
    ("file", "protocol"), [("Shell.kt", Shell), ("SecretVault.kt", Vault), ("Alerts.kt", AlertPlatform)]
)
def test_functions_for_python(file, protocol):
    """Kotlin has a function for each method of the protocol, with the same number of parameters."""
    methods = {name: value for name, value in vars(protocol).items() if inspect.isfunction(value) and name[0] != "_"}
    assert methods
    for name, method in methods.items():
        parameters = _find(file, rf"\n    fun {name}\((.*?)\)")
        assert parameters.count(":") == len(inspect.signature(method).parameters) - 1


@pytest.mark.parametrize("kotlin_class", ["SecretVault", "Alerts"])
def test_fields_of_the_shell(kotlin_class):
    """Chaquopy offers a property of Kotlin only as a method, unless it is a field."""
    assert isinstance(vars(Shell)[_find("Shell.kt", rf"@JvmField val (\w+) = {kotlin_class}\(")], property)


def test_alert_problems():
    code = (KOTLIN / "Alerts.kt").read_text(encoding="utf-8")
    assert tuple(re.findall(r'"(\w+)"\.takeUnless', code)) == PROBLEMS


@pytest.mark.parametrize("function", ["start", "runReminders", "hasStorage", "synchronize"])
def test_functions_of_the_entry_point(function):
    assert hasattr(mobile, _find("PythonServer.kt", rf'fun {function}\([^"]*?call\("(\w+)"'))


def test_login_page():
    assert AUTHORIZATION_URL.startswith(_find("Shell.kt", r'startsWith\("(.+?)"\)'))
