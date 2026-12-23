"""Lets MkDocs use the repository as it is, so that nothing has to be written twice.

The README becomes the start page, and its list of documents the menu. Links to files outside
``docs/`` go to GitHub.
"""

import posixpath
import re
from pathlib import Path

from mkdocs.structure.files import File

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\]\((?![a-z]+:|#)([^)#\s]+)(#[^)\s]*)?\)")


def _readme() -> str:
    return (ROOT / "README.md").read_text(encoding="utf-8")


def on_config(config):
    """Build the menu from the headings and links below "Documentation" in the README."""
    listed = re.search(r"^## Documentation$(.*?)^## ", _readme(), re.M | re.S)[1]
    menu = [{"Overview": "index.md"}]
    for section in re.split(r"^### ", listed, flags=re.M)[1:]:
        title = section.partition("\n")[0]
        pages = [{name: path} for name, path in re.findall(r"\[(.+?)\]\(docs/(.+?\.md)\)", section)]
        if pages:
            menu.append({title: pages})
    config.nav = menu
    return config


def on_files(files, config):
    files.append(File.generated(config, "index.md", content=_readme()))
    return files


def on_page_markdown(markdown, page, config, files):
    """Point links that leave ``docs/`` to the repository."""
    folder = "" if page.file.src_uri == "index.md" else "docs"

    def target(match: re.Match) -> str:
        path = posixpath.normpath(posixpath.join(folder, match[1]))
        anchor = match[2] or ""
        if path.startswith("docs/") and path.endswith(".md"):
            return f"]({path.removeprefix('docs/')}{anchor})"
        return f"]({config.repo_url}/blob/dev/{path}{anchor})"

    return LINK.sub(target, markdown)
