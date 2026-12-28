"""Check the tag of a release and print its version and version code as outputs for GitHub Actions."""

import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST_TAGS = ["git", "tag", "--list"]
TAG = re.compile(r"v(0|[1-9]\d?)\.(0|[1-9]\d?)\.(0|[1-9]\d?)")  # two digits per part, because of the version code


def parse(tag: str) -> tuple[int, ...] | None:
    """Read a version from a tag.

    Args:
        tag: The name of the tag.

    Returns:
        The version of a tag like v1.2.3, None for other tags.
    """
    match = TAG.fullmatch(tag)
    return tuple(int(part) for part in match.groups()) if match else None


def version_code(version: tuple[int, ...]) -> int:
    """The version code for Android, calculated as in android/app/build.gradle.kts.

    Args:
        version: Major, minor and patch.

    Returns:
        The number, which grows with every version.
    """
    major, minor, patch = version
    return major * 10000 + minor * 100 + patch


def check(tag: str, project_version: str, all_tags: Iterable[str]) -> tuple[int, ...]:
    """The version of the tag.

    Args:
        tag: The name of the tag.
        project_version: The version in `pyproject.toml`.
        all_tags: The tags of the repository.

    Returns:
        Major, minor and patch.

    Raises:
        ValueError: If the tag is not valid, does not match pyproject.toml or is not the highest version.
    """
    version = parse(tag)
    if version is None:
        raise ValueError(f"The tag {tag} is not a version like v1.2.3 with at most two digits per part")
    if tag != f"v{project_version}":
        raise ValueError(f"The tag {tag} does not match the version {project_version} in pyproject.toml")
    newer = [other for other in all_tags if (parse(other) or (0,)) > version]
    if newer:
        raise ValueError(f"The version of {tag} must be higher than the versions before: {', '.join(newer)}")
    return version


def main() -> None:
    """Check the tag given as argument."""
    tag = sys.argv[1]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    tags = subprocess.run(LIST_TAGS, cwd=ROOT, check=True, capture_output=True, text=True)  # noqa: S603 - fixed command
    try:
        version = check(tag, project["version"], tags.stdout.split())
    except ValueError as exc:
        sys.exit(str(exc))
    print(f"version={project['version']}")
    print(f"version_code={version_code(version)}")


if __name__ == "__main__":
    main()
