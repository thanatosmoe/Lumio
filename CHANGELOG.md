# Changelog

All notable changes to **Lumio** (`lumio-optics`) are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

## [0.5.1] — 2026-01-02

### Fixed
- **JCAMP-DX SQZ Decoding**: Fixed ASDF detection regex so SQZ rows containing only `E`/`e` digits (`+5`/`-5`) decode accurately without breaking AFFN scientific notation.
- **Strict Unit Integrity (No Silent Guessing)**: `BrukerOpusReader` (unknown/missing `DXU`) and `RenishawWdfReader` (omitted `YLST` or unknown Y unit code) now mark `unit="unknown"` and emit `DiagnosticWarning` instead of silently defaulting to `"cm-1"` / `"counts"`.
- **Malformed-File Hardening**: Guarded legacy SPC `0x4D` exponent overflow (`MalformedFileError`), tightened OPUS parameter type and data-block bounds checks, and routed `AgilentCaryReader` through `decode_text()` to reject binary NUL bytes cleanly.
- **NumPy 1.26 & 2.x Compatibility**: Added a shared `trapezoid_integral()` helper so `colorimetry` and `normalize` run cleanly on both NumPy 1.26 and NumPy 2.x.
- **1D Modality & Optimizer Guards**: All 1D processing stages now raise typed `AnalysisNotApplicableError` on 2D beam images; `deconvolve_peaks` and `fit_thin_film_thickness(..., fit_cauchy=True)` enforce safe initial-guess bounds and convergence/finiteness checks; `thin_film_fit_cauchy=True` now triggers pipeline execution cleanly.
- **LaTeX Escaping & Raw Overlay**: Replaced sequential LaTeX `.replace()` with single-pass `escape_latex()` (preventing backslash double-escaping) and reused it in batch comparison tables; SVG and WebUI raw overlays now check Y-axis unit/label consistency so normalized spectra are not squashed.
- **Structured Multi-Surface Errors**: Invalid CLI, WebUI, and MCP parameters (including half-specified ROI bounds) now return structured `LumioError` responses (CLI exit code 1, WebUI HTTP 422 JSON, MCP `{"error": ...}`) instead of unhandled exceptions.
- **Release Hygiene**: Added `review.md` to `.github/workflows/release.yml` wheel/sdist leak assertions.

### Verified
- Expanded test suite to **65 passing unit, reader, surface, and analytical physics regression tests**.

---

## [0.5.0] — 2026-01-02

### Added
- **Global Multi-Peak Deconvolution**: `deconvolve_peaks()` and CLI `--deconvolve` / `--deconv-model` / `--deconv-n-peaks` / `--deconv-centers` for simultaneous bounded fitting of overlapping Gaussian, Lorentzian, and Voigt peaks with relative area fractions (`area_fraction`), global RMSE, and $R^2$.
- **Deconvolution Visualization**: Pure-SVG (`render_svg`) and Local WebUI canvas now render individual dashed sub-peak components alongside the composite envelope fit.
- **Bruker OPUS Native Reader** (`bruker_opus`, priority `85`): Binary `.0`/`.1`/`.2`/`.opus` parser with `\x0a\x0a\xfe\xfe` magic detection, block directory decoding (`AB`/`TR`/`RF`/`SC`), `FXV`/`LXV`/`NPT`/`CSF` parameters, and instrument metadata.
- **Agilent / Varian Cary WinUV Reader** (`agilent_cary`, priority `65`): Native dual-header `.csv` parser with unit detection (`Abs`, `%T`, `%R`), footer metadata extraction, and multi-channel warning.
- **Dispersive Thin-Film TMM**: Cauchy and Sellmeier wavelength-dependent refractive index models, built-in material presets (`SiO2`, `TiO2`, `Si3N4`, `BK7`, `Si`), and optional joint `(d, A, B)` Cauchy refinement (`--thin-film-material`, `--thin-film-fit-cauchy`).
- **Photometry Metrics**: Luminous Efficacy of Radiation (`ler_lm_per_w`, lm/W, $K_m = 683.002$) and CIE 1931 excitation purity (`excitation_purity`) in `ColorimetryMetrics`.
- **Non-Destructive ROI Cropping**: `crop_x_range()` across SDK (`x_range`), CLI (`--x-min`/`--x-max`), MCP, and WebUI (**Shift + Drag** box selection on canvas) while preserving immutable `ir.raw`.
- **Self-Contained Offline HTML Lab Report**: `render_html_report()` / `result.save_html()` / `-o report.html` / WebUI `Export .html` (zero external CDN, embedded vector SVG + CIE horseshoe, copyable LaTeX, print-to-PDF styling, full provenance log).

### Verified
- Expanded test suite to **55 passing unit & analytical physics regression tests**.

---

## [0.4.1] — 2026-01-02

### Added
- Official PyPI release under **`lumio-optics`** (`pip install lumio-optics`, importing as `lumio`).
- Automated GitHub Actions release pipeline (`.github/workflows/release.yml`) with OIDC Trusted Publisher, `twine check --strict`, isolated wheel smoke tests, and automatic GitHub Release asset upload.

---

## [0.4.0] — 2026-01-01

### Added
- **Batch Multi-Spectrum Comparison**: `lumio.compare()` SDK, `lumio compare` CLI, and WebUI multi-file drag-and-drop overlay with Okabe-Ito colorblind-safe SVG plots and CSV/Markdown/LaTeX summary tables.
- **CIE 13.3-1995 CRI ($R_a$ & $R_9$)** and vector **CIE 1931 Chromaticity Horseshoe** SVG renderer (`render_cie_diagram_svg`).
- **Intensity Normalization**: `max`, `minmax`, `area`, and `zscore` (`--normalize`).
- **Reader Hardening**: JCAMP-DX ASDF compressed decoding (`SQZ`/`DIF`/`DUP`), legacy Galactic SPC `0x4D` (224-byte header), and Ocean Insight European decimal comma support.
- **GitHub Pages Documentation Site**: Published at https://thanatosmoe.github.io/Lumio/.

---

## [0.3.0] — 2026-01-01

### Added
- **Local Offline WebUI** (`lumio webui`): Self-contained FastAPI workbench with zero external CDN dependencies.
- **Stdio MCP Server** (`lumio mcp`): 4 bounded tools (`lumio_inspect_file`, `lumio_analyze_spectrum`, `lumio_slice_spectrum`, `lumio_export_report`) with strict stdout JSON-RPC hygiene.
- **2D Rotated Elliptical Gaussian Laser Beam Profiling** (`beam_image` reader + `fit_beam_gaussian_2d` + Viridis heatmap SVG).
- **Renishaw WiRE `.wdf`** and **Thermo Fisher OMNIC `.spa`** native binary readers.
- **Exact $2\times 2$ Fresnel Thin-Film TMM** solver and thickness fitting.
- **Voigt** peak line-shape fitting.

---

## [0.1.0] — 2026-01-01

### Added
- Initial `OpticsIR` v1.0 Pydantic v2 contract with immutable `raw` arrays and `ProvenanceStep` tracking.
- Built-in readers for Ocean Insight, JCAMP-DX, Galactic SPC (`0x4B`), and delimited CSV/TSV.
- Exact CODATA unit conversions, sparse ALS/AirPLS/polynomial baselines, Savitzky-Golay/Gaussian smoothing, Gaussian/Lorentzian peak fitting, CIE 1931/CCT, Tauc bandgap, and JSON/Markdown/LaTeX/SVG renderers.
