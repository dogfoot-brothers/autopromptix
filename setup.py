import re
from pathlib import Path

from setuptools import find_packages, setup

ROOT = Path(__file__).parent
VERSION = re.search(r'"(.+)"', (ROOT / "autopromptix/version.py").read_text()).group(1)
URL = "https://github.com/dogfoot-brothers/autopromptix"


def long_description() -> str:
    """The README with links that also work on PyPI, to the files of this version on GitHub."""

    def absolute(match: re.Match) -> str:
        path = match[1]
        # GitHub shows "blob" as a page. An image needs the file itself.
        kind = "raw" if re.search(r"\.(png|jpe?g|gif|svg|webp)$", path) else "blob"
        return f"]({URL}/{kind}/v{VERSION}/{path}"

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    return re.sub(r"\]\((?![a-z]+:|#)([^)#\s]+)", absolute, readme)


OPENAI = ["openai>=3.74"]
ANTHROPIC = ["anthropic>=2.23"]
GEMINI = ["google-genai>=3.0"]
LANGCHAIN = ["langchain-core>=1.0"]
POSTGRES = ["psycopg[binary,pool]>=3.2"]
MONGODB = ["pymongo>=4.9"]
REDIS = ["redis>=5.0"]
MCP = ["mcp>=2.4,<3"]
GRAPHQL = ["graphql-core>=3.3"]
AI = OPENAI + ANTHROPIC + GEMINI
SERVER = POSTGRES + MONGODB + REDIS + GRAPHQL

setup(
    name="autopromptix",
    version=VERSION,
    author="AutoPromptix Team",
    description="Automated testing and improvement of AI prompts",
    long_description=long_description(),
    long_description_content_type="text/markdown",
    url=URL,
    license="Apache-2.0",
    packages=find_packages(include=["autopromptix", "autopromptix.*"]),
    # The built dashboard, see dashboard/README.md.
    package_data={"autopromptix": ["static/*", "static/assets/*"]},
    python_requires=">=3.11",
    install_requires=[
        "flask>=3.0",
        "flask-cors>=6.0",
        "flask-socketio>=5.5",
        "python-dotenv>=1.0",
        "pyyaml>=6.0",
        "rapidfuzz>=3.5",
        "simple-websocket>=1.0",
    ],
    extras_require={
        "openai": OPENAI,
        "anthropic": ANTHROPIC,
        "gemini": GEMINI,
        "langchain": LANGCHAIN,
        "postgres": POSTGRES,
        "mongodb": MONGODB,
        "redis": REDIS,
        "graphql": GRAPHQL,
        "mcp": MCP,
        "ai": AI,
        "server": SERVER,
        "all": AI + LANGCHAIN + SERVER + MCP,
        "dev": ["pytest>=8", "pytest-cov>=5", "pytest-xdist>=3.6", "flake8>=7",
                "python-socketio[client]>=5.11", "requests>=2.31", "fakeredis>=2.26",
                "mongomock>=4.3", "openapi-spec-validator>=0.7"],
        "docs": ["mkdocs>=1.6,<2"],
    },
    entry_points={"console_scripts": ["autopromptix=autopromptix.cli:main"]},
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Topic :: Software Development :: Testing",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
    ],
)
