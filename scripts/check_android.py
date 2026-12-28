"""Check the names and values that the Kotlin code shares with Python and JavaScript.

The code is searched with patterns, which have to be adapted if it is written differently.
"""

import inspect
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path

from jl_teacher import create_app, mobile
from jl_teacher.alerts import PROBLEMS, AlertPlatform
from jl_teacher.config import PROJECT_ROOT, Settings
from jl_teacher.shell import Shell, Vault
from jl_teacher.storage.oauth import AUTHORIZATION_URL
from jl_teacher.web.responses import ACCESS_COOKIE

KOTLIN = PROJECT_ROOT / "android/app/src/main/java/dev/jlteacher/app"
SCRIPTS = PROJECT_ROOT / "src/jl_teacher/static/js"
PROTOCOLS = {"Shell.kt": Shell, "SecretVault.kt": Vault, "Alerts.kt": AlertPlatform}
ENTRY_POINTS = ("start", "runReminders", "hasStorage", "synchronize")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _find(file: str, pattern: str) -> str:
    """The first group of the pattern in a Kotlin file, empty if it does not match."""
    match = re.search(pattern, _read(KOTLIN / file))
    return match[1] if match else ""


def _routes() -> dict[str, str]:
    """The endpoints of the app by path."""
    with tempfile.TemporaryDirectory() as folder:
        app = create_app(Settings(db_path=Path(folder) / "app.db"))
        return {rule.rule: rule.endpoint for rule in app.url_map.iter_rules()}


def protocol_problems(file: str, code: str, protocol: type) -> Iterator[str]:
    """Methods of a protocol that the Kotlin class lacks or that take another number of parameters.

    Args:
        file: Name for the messages.
        code: The Kotlin code.
        protocol: The protocol that Python expects.

    Yields:
        One line per method.
    """
    for name, method in vars(protocol).items():
        if not inspect.isfunction(method) or name.startswith("_"):
            continue
        found = re.search(rf"\n    fun {name}\((.*?)\)", code)
        if found is None:
            yield f"{file} lacks the function {name}"
        elif found[1].count(":") != len(inspect.signature(method).parameters) - 1:
            yield f"{file}: {name} has another number of parameters than in Python"


def _python_problems() -> Iterator[str]:
    """Differences between Kotlin and Python."""
    if _find("PythonServer.kt", r'val cookie get\(\) = "(\w+)=') != ACCESS_COOKIE:
        yield "PythonServer.kt: the name of the cookie is not ACCESS_COOKIE"
    for file, protocol in PROTOCOLS.items():
        yield from protocol_problems(file, _read(KOTLIN / file), protocol)
    for kotlin_class in ("SecretVault", "Alerts"):
        # Chaquopy offers a property of Kotlin only as a method, unless it is a field
        name = _find("Shell.kt", rf"@JvmField val (\w+) = {kotlin_class}\(")
        if not isinstance(vars(Shell).get(name), property):
            yield f"Shell.kt: the field for {kotlin_class} is no property of the protocol Shell"
    if tuple(re.findall(r'"(\w+)"\.takeUnless', _read(KOTLIN / "Alerts.kt"))) != PROBLEMS:
        yield "Alerts.kt: the problems differ from alerts.PROBLEMS"
    for function in ENTRY_POINTS:
        if not hasattr(mobile, _find("PythonServer.kt", rf'fun {function}\([^"]*?call\("(\w+)"') or "-"):
            yield f"PythonServer.kt: {function} calls no function of mobile.py"
    login = _find("Shell.kt", r'startsWith\("(.+?)"\)')
    if not login or not AUTHORIZATION_URL.startswith(login):
        yield "Shell.kt: the login page of Google is not allowed"


def _route_problems() -> Iterator[str]:
    routes = _routes()
    if routes.get(_find("SessionExport.kt", r'PATH = "(.+)"')) != "transfer.export_file":
        yield "SessionExport.kt: PATH is not the address of the export"
    if _find("SharedContent.kt", r'PATH = "(.+)"') in ("", *routes):
        yield "SharedContent.kt: PATH is missing or an address of the server"


def _page_problems() -> Iterator[str]:
    """Differences between Kotlin and the functions that the page offers."""
    code = "".join(map(_read, KOTLIN.glob("*.kt")))
    exported = re.search(r"jlTeacher: \{ (.+?) \}", _read(SCRIPTS / "shell.js"))
    if set(re.findall(r"window\.jlTeacher\.(\w+)\(", code)) != set(exported[1].split(", ") if exported else ()):
        yield "shell.js: the functions of window.jlTeacher are not the ones that Kotlin calls"
    fields = ", ".join(re.findall(r'\.put\("(\w+)"', _read(KOTLIN / "SharedContent.kt")))
    if f"share({{ {fields} }})" not in _read(SCRIPTS / "share-sheet.js"):
        yield "share-sheet.js: share() takes other fields than SharedContent.kt sends"


def android_problems() -> Iterator[str]:
    """All differences between the Android shell and the app.

    Yields:
        One line per problem.
    """
    yield from _python_problems()
    yield from _route_problems()
    yield from _page_problems()
