"""Export of the versions for the Android app."""

from scripts.export_android_requirements import apply_overrides


def test_apply_overrides():
    exported = "flask==3.1.3\nmarkupsafe==3.0.4\nidna==3.22 ; sys_platform != 'x'\n"
    expected = "flask==3.1.3\nmarkupsafe==3.0.3\nidna==3.22 ; sys_platform != 'x'\n"
    assert apply_overrides(exported, {"markupsafe": "3.0.3"}) == expected
