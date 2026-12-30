"""What a release needs before the workflow can publish it."""

import importlib.util
import re
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from autopromptix.version import __version__

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG = """# Changelog

## [2.0.0] - 2026-03-01

See the [guide](docs/GUIDE.md#start) and [this](https://example.com).

### Added
- Something

## [1.0.0] - Unreleased

- First

---

The end
"""


@pytest.fixture
def release():
    spec = importlib.util.spec_from_file_location("release", ROOT / "tools/release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_notes_are_the_section_of_the_version(release):
    notes = release.release_notes("2.0.0", CHANGELOG, "v2.0.0")
    files = "https://github.com/dogfoot-brothers/autopromptix/blob/v2.0.0"
    assert notes.startswith(f"See the [guide]({files}/docs/GUIDE.md#start)")
    assert "[this](https://example.com)" in notes
    assert notes.endswith("### Added\n- Something")
    assert release.release_notes("1.0.0", CHANGELOG) == "- First"


@pytest.mark.parametrize("version, tag, message", [
    ("2.0.0", "v2.0.1", "The tag is v2.0.1"),
    ("2.0.0", "2.0.0", "The tag is 2.0.0"),
    ("1.0.0", "v1.0.0", "needs the date"),
    ("3.0.0", None, "no section"),
    ("2.0", None, "no section"),
])
def test_what_cannot_be_released(release, version, tag, message):
    with pytest.raises(ValueError, match=message):
        release.release_notes(version, CHANGELOG, tag)


def test_the_current_version_has_notes(release, capsys):
    release.main([])
    assert capsys.readouterr().out.strip()
    with pytest.raises(SystemExit, match="The tag is v0"):
        release.main(["v0"])


def describe(monkeypatch, readme=None) -> str:
    """The long description that setup.py gives to setuptools."""
    given = {}
    # A new environment has no setuptools since Python 3.12. pip installs it only to build.
    monkeypatch.setitem(sys.modules, "setuptools", SimpleNamespace(
        setup=lambda **settings: given.update(settings), find_packages=lambda **options: []))
    if readme is not None:
        read = Path.read_text
        monkeypatch.setattr(Path, "read_text", lambda path, *args, **options: (
            readme if path.name == "README.md" else read(path, *args, **options)))
    runpy.run_path(str(ROOT / "setup.py"))
    return given["long_description"]


def test_links_of_the_description_work_on_pypi(monkeypatch):
    text = describe(monkeypatch)
    links = re.findall(r"\]\(([^)\s]+)", text) + re.findall(r'(?:src|href)="([^"]+)"', text)
    assert links
    assert not [link for link in links if not link.startswith(("https://", "#"))]
    version = re.escape(__version__)
    for path in re.findall(rf"autopromptix/(?:blob|raw)/v{version}/([^)#\s]+)", text):
        assert (ROOT / path).exists()


def test_only_relative_links_of_the_description_change(monkeypatch):
    text = describe(monkeypatch, "[a](docs/A.md#b) [c](#c) [d](https://d.dev) ![e](docs/e.png)")
    files = "https://github.com/dogfoot-brothers/autopromptix"
    assert text == (
        f"[a]({files}/blob/v{__version__}/docs/A.md#b) [c](#c) [d](https://d.dev) "
        f"![e]({files}/raw/v{__version__}/docs/e.png)"
    )
