# Contributing to AutoPromptix

Thank you for your interest in contributing to AutoPromptix! This document provides guidelines and information for contributors to help make the contribution process smooth and effective.

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
- [Contributing Guidelines](#contributing-guidelines)
- [Pull Request Process](#pull-request-process)
- [Coding Standards](#coding-standards)
- [Testing](#testing)
- [Documentation](#documentation)
- [Issue Reporting](#issue-reporting)
- [Community](#community)
- [Release Process](#release-process)

## Code of Conduct

By participating in this project, you agree to abide by our Code of Conduct. We are committed to providing a welcoming and inclusive environment for all contributors.

### Our Standards

- **Be respectful**: Treat all community members with respect and kindness
- **Be inclusive**: Welcome newcomers and help them get started
- **Be collaborative**: Work together towards common goals
- **Be constructive**: Provide helpful feedback and suggestions
- **Be patient**: Understand that people have different skill levels and backgrounds

## Getting Started

### Prerequisites

- Python 3.11 or higher
- Node.js 22.12 or higher (for dashboard frontend)
- Git for version control
- A GitHub account

### Project Structure

```
autopromptix/
├── autopromptix/               # The Python package
│   ├── core/
│   │   ├── decorators.py       # Test decorators and function registry
│   │   ├── runtime.py          # use_prompt() and use_param()
│   │   ├── test_runner.py      # Test and improve loop
│   │   ├── prompt_improver.py  # Proposes better prompts
│   │   ├── prompt_optimizer.py # Turns a request into a prompt
│   │   ├── scorer.py           # Scoring
│   │   ├── llm_integration.py  # LLM providers
│   │   ├── test_data_pool.py   # Test data pools
│   │   ├── storage.py          # What is stored, for any database
│   │   ├── backends.py         # SQLite, PostgreSQL and MongoDB
│   │   ├── reports.py          # Runs as HTML, Markdown, CSV, JSON and JUnit
│   │   ├── insights.py         # Trends and what stands out
│   │   ├── usage.py            # Records the tokens of LLM calls; tokens.py adds them up
│   │   ├── budgets.py          # Limits for testing, and their alerts
│   │   ├── usage_report.py     # Usage as a file; usage_advice.py finds savings
│   │   ├── accounts.py         # Users, roles, sessions and API tokens
│   │   ├── webhooks.py         # Events for other systems
│   │   ├── plugins.py          # Scorers, providers, databases and formats by name
│   │   ├── cache.py            # Cache of LLM replies
│   │   └── values.py           # Checking and serializing values
│   ├── api/
│   │   ├── server.py           # The servers, Socket.IO, functions, pools, optimization
│   │   ├── common.py           # Access control, versions, reading requests
│   │   ├── team.py             # Login, users, comments, activity
│   │   ├── analysis.py         # Reports, trends, prompt history
│   │   ├── usage.py            # Usage, prices, budgets
│   │   ├── integrations.py     # Webhooks, batch, GraphQL, OpenAPI
│   │   ├── graphql_schema.py
│   │   └── openapi.py
│   ├── cli.py                  # The autopromptix command; cli_usage.py has usage and budgets
│   └── static/                 # The built dashboard (not in Git)
├── dashboard/frontend/         # React + TypeScript UI
├── action.yml                  # The GitHub Action
├── integrations/               # Its script, and the Jenkins step
├── deploy/kubernetes/
├── docker/                     # Dockerfile and Compose files
├── docs/                       # Guides and reference, listed in the README
├── tools/                      # Python reference, website, release notes
├── mkdocs.yml                  # The same documents as a website
├── examples/                   # Run by the tests
└── tests/                      # unit/ and integration/
```

## Development Setup

### 1. Fork and Clone

```bash
# Fork the repository on GitHub, then clone your fork
git clone https://github.com/YOUR_USERNAME/autopromptix.git
cd autopromptix

# Add upstream remote
git remote add upstream https://github.com/dogfoot-brothers/autopromptix.git
```

### 2. Set up Python Environment

```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# On Windows:
venv\Scripts\activate
# On macOS/Linux:
source venv/bin/activate

# Install in development mode
pip install -e ".[all,dev]"
```

### 3. Set up Dashboard Frontend (Optional)

```bash
cd dashboard/frontend
npm ci
```

### 4. Verify Installation

```bash
# Run tests
python -m pytest

# Start the server
autopromptix serve --load examples/unified_example.py

# Start dashboard frontend (in another terminal)
cd dashboard/frontend
npm run dev
```

## Contributing Guidelines

### Types of Contributions

We welcome various types of contributions:

- **Bug fixes**: Fix existing issues
- **New features**: Add new functionality
- **Documentation**: Improve or add documentation
- **Tests**: Add or improve test coverage
- **Examples**: Provide usage examples
- **Performance**: Optimize existing code
- **Refactoring**: Improve code structure

### Before You Start

1. **Check existing issues**: Look for existing issues related to your contribution
2. **Create an issue**: For new features or significant changes, create an issue first to discuss
3. **Small changes**: For small bug fixes or documentation updates, you can directly create a PR

### Branch Naming Convention

Use descriptive branch names with prefixes:

- `feature/your-feature-name` - New features
- `fix/issue-description` - Bug fixes
- `docs/documentation-update` - Documentation changes
- `test/test-improvement` - Test additions/improvements
- `refactor/code-improvement` - Refactoring

Examples:
- `feature/async-test-runner`
- `fix/storage-memory-leak`
- `docs/api-reference-update`

## Pull Request Process

### 1. Prepare Your Changes

```bash
# Create a new branch
git checkout -b feature/your-feature-name

# Make your changes
# ... edit files ...

# Add and commit changes
git add .
git commit -m "Add feature: your feature description"

# Push to your fork
git push origin feature/your-feature-name
```

### 2. Create Pull Request

1. Go to your fork on GitHub
2. Click "New Pull Request"
3. Select the base branch (usually `dev`)
4. Describe what changed and why
5. Submit the pull request

### 3. PR Requirements

- **Clear description**: Explain what your changes do and why
- **Issue reference**: Link to related issues
- **Tests**: Include tests for new functionality
- **Documentation**: Update documentation if needed
- **Code quality**: Follow coding standards
- **Small commits**: Keep commits focused and atomic

### 4. Review Process

1. **Automated checks**: Ensure all CI checks pass
2. **Code review**: Maintainers will review your code
3. **Address feedback**: Make requested changes
4. **Approval**: PR will be approved and merged

## Coding Standards

### Python Code Style

We follow PEP 8 with some modifications:

```python
# Use type hints
def process_test_data(data: dict[str, Any]) -> TestResult:
    """Process test data and return result."""
    pass

# Use descriptive variable names
test_results = []
function_metadata = get_function_metadata(func)

# Use docstrings for classes and functions
class TestRunner:
    """Runs tests for AI functions with prompt optimization."""
    
    def run_test(self, function: callable, test_case: TestCase) -> TestResult:
        """Run a single test case against the function.
        
        Args:
            function: The function to test
            test_case: Test case data
            
        Returns:
            Test result with success/failure status
        """
        pass
```

### Frontend Code Style

For React/TypeScript frontend:

```typescript
// Use functional components with hooks
const Dashboard: React.FC = () => {
  const [loading, setLoading] = useState(false)
  
  return <div>Dashboard content</div>
}

// Use proper TypeScript interfaces
interface TestPoolData {
  name: string
  description: string
  test_cases: TestCase[]
}

// Use meaningful component names
export default Dashboard
```

### File Formatting

- **Always end files with a newline character**
- Use consistent indentation (4 spaces for Python, 2 spaces for JavaScript/TypeScript)
- Remove trailing whitespace
- Use meaningful file and variable names

## Testing

### Writing Tests

```python
# Test file example: tests/unit/test_example.py
from autopromptix.core import autopromptix, test_runner


def test_errors_fail_the_run():
    @autopromptix.test(test_cases=["x"])
    def broken(text):
        raise RuntimeError("boom")

    report = test_runner.run(broken._autopromptix_id)
    assert not report.passed
```

`tests/conftest.py` gives every test its own storage, registry and mock LLM. Use the `fake_llm`
fixture to decide what the LLM answers.

### Running Tests

```bash
# Run all tests
python -m pytest

# Run specific test file
python -m pytest tests/unit/test_scorer.py

# Run with coverage
python -m pytest --cov

# Lint
flake8 .

# Run frontend tests
cd dashboard/frontend
npm run lint
npm test
```

### Test Coverage

- Maintain at least 90% test coverage (checked in CI)
- Add tests for new features
- Test both success and error scenarios
- Include integration tests where appropriate

## Documentation

### Docstrings and the Python reference

Everything in `__all__` of `autopromptix/core/__init__.py` is public. Its docstrings become
[docs/PYTHON.md](docs/PYTHON.md). After a change, write that file again:

```bash
python tools/python_reference.py
```

A docstring says in one sentence what the function does, and then only what the signature does not
show:

```python
def keyword_coverage(text: str, keywords: Optional[list[str]]) -> float:
    """Share of the keywords that occur in the text."""
```

If arguments need an explanation, list them under `Args:`, one per line.

### Guides

- The README says what the tool is and how to start. Everything else is in `docs/`.
- A new page needs a link in the README's list. The website takes its menu from there too.
- Describe a new option, variable or decorator setting where the others of its kind are.
- Breaking changes go into [MIGRATION_GUIDE.md](MIGRATION_GUIDE.md), all changes into
  [CHANGELOG.md](CHANGELOG.md).

`tests/unit/test_docs.py` checks this. It finds broken links and undocumented options, compares the
Python reference with the code, runs the examples, and follows the samples of the guides like a reader.
Its class `Page` says how a sample is understood.

To see the website, install its tools and start it:

```bash
pip install -e ".[docs]"
mkdocs serve
```

`mkdocs build --strict` runs in CI. The site is not published.

## Issue Reporting

### Bug Reports

When reporting bugs, include:

1. **Clear title**: Descriptive summary of the issue
2. **Environment**: Python version, OS, package versions
3. **Steps to reproduce**: Detailed steps to recreate the bug
4. **Expected behavior**: What should happen
5. **Actual behavior**: What actually happens
6. **Code samples**: Minimal reproducible example
7. **Error messages**: Full error traceback if applicable

### Feature Requests

For feature requests, include:

1. **Use case**: Why is this feature needed?
2. **Proposed solution**: How should it work?
3. **Alternatives**: Other ways to achieve the same goal
4. **Implementation ideas**: Technical approach (if you have one)

## Community

### Communication Channels

- **GitHub Issues**: Bug reports and feature requests
- **GitHub Discussions**: General questions and ideas
- **Pull Requests**: Code contributions and reviews

### Getting Help

1. **Check documentation**: Start with [Troubleshooting](docs/TROUBLESHOOTING.md) and the list in the [README](README.md#documentation)
2. **Search issues**: Check if your question was already asked
3. **Create an issue**: For bugs or feature requests
4. **Join discussions**: For general questions

### Recognition

Contributors will be recognized in:
- Release notes for significant contributions
- GitHub contributors section

## Release Process

### Versioning

We use [Semantic Versioning](https://semver.org/):
- **MAJOR**: Breaking changes
- **MINOR**: New features (backward compatible)
- **PATCH**: Bug fixes (backward compatible)

### Set up once

Only the owner of the project can do this. There is no password or token to store: PyPI trusts the
workflow `release.yml` of this repository.

1. Create an account on [pypi.org](https://pypi.org/account/register/) and turn on two-factor
   authentication.
2. Open [Publishing](https://pypi.org/manage/account/publishing/) in the account and add a pending
   publisher for GitHub:

   | Field | Value |
   |---|---|
   | PyPI Project Name | `autopromptix` |
   | Owner | `dogfoot-brothers` |
   | Repository name | `autopromptix` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   This does not reserve the name. It belongs to the project from the first release on.
3. On GitHub, open Settings > Environments and create `pypi`. Add yourself under "Required reviewers",
   so that nothing is published without your approval. Under "Deployment branches and tags", allow only
   tags that match `v*`.

### Release a version

1. In a pull request to `dev`, set the version in `autopromptix/version.py`, and in `CHANGELOG.md`
   replace "Unreleased" with the date: `## [1.1.0] - 2026-01-31`. `python tools/release.py v1.1.0`
   checks both and shows the release notes.

   Only for the first release, also change the installation instructions, because the page on PyPI shows
   the README of that version for good. Replace the `git+https://` address with
   `pip install "autopromptix[ai]"` and say that only a checkout needs the step that builds the dashboard.
   The places are the README, `docs/GETTING_STARTED.md`, `docs/CI.md`, `integrations/jenkins/` and
   `ai-context/project-brief.md`.
2. Try it: on GitHub, open Actions > Release > Run workflow and choose `dev`. This does everything except
   publishing. The package is attached to the run as `dist`.
3. Wait until CI has passed on `dev`. The release does not run the tests again.
4. Tag that commit. This starts the release:

   ```bash
   git fetch origin
   git tag v1.1.0 origin/dev
   git push origin v1.1.0
   ```

5. Approve the job `pypi` in the run. The package goes to PyPI, then the release appears on GitHub.
6. Check it in a new environment: `pip install autopromptix`, then `autopromptix serve`.

If the job `build` fails, nothing was published: delete the tag (`git push --delete origin v1.1.0` and
`git tag --delete v1.1.0`), fix the problem and tag again. If the job `github` fails, run only the failed
jobs again. A version on PyPI can never be replaced. Fix a mistake there with a new version.

## Thank You

Thank you for contributing to AutoPromptix! Your contributions help make AI function testing and improvement more accessible to everyone.

For questions about contributing, feel free to create an issue or reach out to the maintainers.

---

**Happy Coding!** 🚀
