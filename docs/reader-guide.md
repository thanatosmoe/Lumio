# Adding a New Instrument Reader to Lumio

This guide defines the exact contract for contributing a new instrument format `Reader` (e.g., Horiba, Renishaw `.wdf`, Thermo `.spa`, Avantes, Bruker OPUS, Thorlabs). Follow this checklist when implementing a new format reader.

---

## 1. Before You Start

1. Check `lumio readers` (or `lumio/readers/registry.py`) to confirm the format is not already supported.
2. Prepare a **minimal sanitized sample file** (`< 50 KB`, trimmed to 100–500 data points if the raw file is large, with sensitive lab/operator metadata removed) that still reproduces the real vendor header/binary structure.
3. Never commit raw multi-megabyte binary dumps into Git.

---

## 2. Implementation Checklist (3 Files Total)

### Step 1: Create `lumio/readers/<vendor_or_format>.py`
Implement the `Reader` protocol from `lumio/readers/base.py`:

- Define stable metadata:
  - `id`: lowercase snake_case slug (e.g. `"renishaw_wdf"`)
  - `display_name`: human-readable vendor/format label
  - `extensions`: tuple of lowercase extensions with leading dot (e.g. `(".wdf",)`)
  - `priority`: integer (`50` for standard vendor formats, `70` for strong binary magic formats, `10` for generic CSV/TSV fallbacks)
- Implement `sniff(self, path: Path, head: bytes) -> float`:
  - Inspect **only** `path.suffix` and `head` (first `<= 8192` bytes). Never read the whole file or raise exceptions during sniffing.
  - Return `0.9–1.0` for unique binary magic bytes or unmistakable vendor headers, `0.5–0.7` for weaker heuristic matches, and `0.0` otherwise.
- Implement `read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR`:
  - Parse x/y numeric arrays and validate equal length, non-empty, finite values.
  - Preserve original axis labels and map to canonical units (`nm`, `cm-1`, `eV`, `THz`, etc.) or `"unknown"` + `DiagnosticWarning(code="missing_x_unit", ...)`.
  - Populate `InstrumentMetadata` (vendor, model, integration time, averages, excitation wavelength if present).
  - Append initial `ProvenanceStep(stage="read", algorithm=self.id, params=...)`.
  - Raise `MalformedFileError` on corrupt/truncated input — never silently return empty or garbage arrays.

### Step 2: Register Explicitly in `lumio/readers/registry.py`
Add an instance of your reader to the static `BUILTIN_READERS` tuple. Do **not** use dynamic module discovery or runtime `globals()` mutation.

### Step 3: Add Tests & Minimal Fixture
- Place the minimal sanitized sample at `tests/fixtures/<reader_id>_sample.<ext>`.
- Add tests in `tests/unittest/test_reader_<reader_id>.py` covering:
  1. `sniff()` returns high confidence on the valid fixture and `0.0` on unrelated files;
  2. `read()` extracts expected point count, axis units, monotonicity, key metadata fields, and finite bounds;
  3. Truncated / corrupted input raises `MalformedFileError`.

---

## 3. Verification Before Opening a PR

```bash
uv run ruff check lumio tests
uv run ruff format --check lumio tests
uv run pytest -q tests/unittest/test_reader_<reader_id>.py tests/unittest/test_readers.py
```

Use branch name `reader/<vendor-or-format>` targeting `dev`, and commit message `feat(readers): add <vendor/format> reader`.
