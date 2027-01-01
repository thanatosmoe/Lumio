# Contributing to Lumio

Thank you for your interest in contributing to **Lumio**! Please review this checklist before opening a pull request.

## Development Setup

```bash
uv venv .venv
uv pip install -e ".[dev,test]"
```

## Branch & Commit Conventions

- Base all feature, fix, and reader branches on `dev` (never commit directly to `main`):
  - `feat/<short-topic>`
  - `fix/<short-topic>`
  - `reader/<vendor-or-format>`
  - `docs/<short-topic>`
  - `test/<short-topic>`
- Use Conventional Commits: `<type>(<scope>): <concise imperative summary>`.
- Keep commits atomic and green.

## Adding a New Instrument Reader

Follow the 3-file checklist in [`docs/reader-guide.md`](docs/reader-guide.md). Ensure any sample fixture committed to `tests/fixtures/` is sanitized and `< 50 KB`.

## Pre-PR Verification Checklist

Run all checks locally before submitting:

```bash
uv run ruff check lumio tests
uv run ruff format --check lumio tests
uv run pytest -q
uv run python -c "import sys, lumio; assert 'matplotlib' not in sys.modules and 'torch' not in sys.modules"
```

Include in your PR description:
1. A minimal reproducible sample fixture or CLI command;
2. Before/after verification output;
3. Unit or analytical physics regression tests.
