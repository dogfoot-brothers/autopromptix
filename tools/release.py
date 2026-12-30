"""Prints the release notes of the current version. With a tag, it also checks that they fit.

    python tools/release.py
    python tools/release.py v1.1.0

The notes are the section of ``CHANGELOG.md``. Used by ``.github/workflows/release.yml``.
"""

import re
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
FILES = "https://github.com/dogfoot-brothers/autopromptix/blob"


def release_notes(version: str, changelog: str, tag: Optional[str] = None) -> str:
    """The text of the version's section, with links that work outside the repository."""
    if tag and tag != f"v{version}":
        raise ValueError(f"The tag is {tag}, but autopromptix/version.py says {version}")
    section = re.search(
        rf"^## \[{re.escape(version)}\] - ([^\n]+)\n(.*?)(?=^## |^---$|\Z)", changelog, re.M | re.S
    )
    if not section or not section[2].strip():
        raise ValueError(f"CHANGELOG.md has no section for {version}")
    if tag and not re.fullmatch(r"\d{4}-\d\d-\d\d", section[1].strip()):
        raise ValueError(f"CHANGELOG.md needs the date of {version}, such as 2026-01-31")
    links = r"\]\((?![a-z]+:|#)([^)\s]+)"
    return re.sub(links, rf"]({FILES}/v{version}/\1", section[2]).strip()


def main(arguments: list[str]) -> None:
    code = (ROOT / "autopromptix/version.py").read_text(encoding="utf-8")
    version = re.search(r'"(.+)"', code)[1]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    try:
        notes = release_notes(version, changelog, *arguments[:1])
    except ValueError as error:
        sys.exit(str(error))
    sys.stdout.reconfigure(encoding="utf-8")
    print(notes)


if __name__ == "__main__":
    main(sys.argv[1:])
