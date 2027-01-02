## Summary

<!-- Briefly describe what this PR adds or fixes, and link any related issue (e.g., Refs #12). -->

## Type of Change

- [ ] New instrument Reader plugin (`lumio/readers/`)
- [ ] Physics / signal processing feature (`lumio/processing/`)
- [ ] Renderer / export format (`lumio/render/`)
- [ ] CLI / SDK / WebUI / MCP enhancement
- [ ] Bug fix
- [ ] Documentation / tests

## Verification

<!-- Paste the exact commands and observed results (e.g. pytest, ruff, sample CLI output). -->

- [ ] `uv run ruff check lumio tests` passes with 0 errors
- [ ] `uv run ruff format --check lumio tests` passes
- [ ] `uv run pytest -q` passes (including analytical physics / edge-case tests)
- [ ] Preserves immutable `OpticsIR.raw`, explicit physical units, and lazy optional imports
- [ ] No large raw binaries (> 100 KB) committed; fixtures are minimal and sanitized
