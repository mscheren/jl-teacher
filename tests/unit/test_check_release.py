import re

import pytest

from jl_teacher.config import PROJECT_ROOT
from scripts.check_release import check, version_code


def test_valid_release():
    version = check("v1.5.0", "1.5.0", ["v1.4.0", "v1.4.10", "v1.5.0", "other", "v2"])
    assert version == (1, 5, 0)
    assert version_code(version) == 10500


@pytest.mark.parametrize(
    ("tag", "project_version", "message"),
    [
        ("v1.5", "1.5", "not a version"),
        ("v1.5.0-beta", "1.5.0", "not a version"),
        ("v1.100.0", "1.100.0", "not a version"),
        ("v1.05.0", "1.05.0", "not a version"),
        ("v1.5.0", "1.4.0", "does not match"),
        ("v1.4.1", "1.4.1", "must be higher.*v1.4.2"),
    ],
)
def test_invalid_release(tag, project_version, message):
    with pytest.raises(ValueError, match=message):
        check(tag, project_version, ["v1.4.0", "v1.4.2"])


def test_version_code_matches_gradle():
    gradle = (PROJECT_ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    assert re.search(r"fold\(0\) \{ code, part -> code \* 100 \+ part\.toInt\(\) \}", gradle)
    assert version_code((1, 2, 3)) == 10203
