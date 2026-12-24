import re
from pathlib import Path

from setuptools import find_packages, setup

ROOT = Path(__file__).parent
VERSION = re.search(r'"(.+)"', (ROOT / "autopromptix/version.py").read_text()).group(1)

OPENAI = ["openai>=3.74"]
ANTHROPIC = ["anthropic>=2.23"]

setup(
    name="autopromptix",
    version=VERSION,
    author="AutoPromptix Team",
    description="Automated testing and improvement of AI prompts",
    long_description=(ROOT / "README.md").read_text(encoding="utf-8"),
    long_description_content_type="text/markdown",
    url="https://github.com/dogfoot-brothers/autopromptix",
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
        "ai": OPENAI + ANTHROPIC,
        "dev": ["pytest>=8", "pytest-cov>=5", "flake8>=7", "python-socketio[client]>=5.11",
                "requests>=2.31"],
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
