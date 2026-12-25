"""android/requirements.txt must match uv.lock, otherwise the APK ships other versions than the desktop app."""

import tomllib

from scripts.export_android_requirements import OVERRIDES, ROOT, TARGET, apply_overrides


def test_apply_overrides():
    exported = "flask==3.1.3\nmarkupsafe==3.0.4\nidna==3.22 ; sys_platform != 'x'\n"
    expected = "flask==3.1.3\nmarkupsafe==3.0.3\nidna==3.22 ; sys_platform != 'x'\n"
    assert apply_overrides(exported, {"markupsafe": "3.0.3"}) == expected


def test_requirements_match_lock():
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    versions = {package["name"]: package["version"] for package in packages} | OVERRIDES
    root = next(package for package in packages if package["name"] == "jl-teacher")
    lines = [line for line in TARGET.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    pinned = dict(line.split(" ;")[0].split("==") for line in lines)
    assert pinned == {name: versions[name] for name in pinned}, "run scripts/export_android_requirements.py"
    assert {dependency["name"] for dependency in root["dependencies"]} <= set(pinned)
