<div align="center">

<p>
  <img src="https://raw.githubusercontent.com/thanatosmoe/Lumio/main/docs/assets/logo.png" alt="Lumio" width="320">
</p>

**Local-first, open-source parsing and deterministic physics analysis for optoelectronic & spectroscopic data.**

<p>
  <a href="https://pypi.org/project/lumio-optics/"><img src="https://img.shields.io/pypi/v/lumio-optics?style=flat-square&color=2563eb&label=PyPI" alt="PyPI"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="https://github.com/thanatosmoe/Lumio/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-22c55e?style=flat-square" alt="License Apache-2.0"></a>
  <a href="https://thanatosmoe.github.io/Lumio/"><img src="https://img.shields.io/badge/docs-online-0f172a?style=flat-square" alt="Documentation"></a>
</p>

<p>
  <strong>English</strong> | <a href="https://github.com/thanatosmoe/Lumio/blob/main/README_zh-CN.md">简体中文</a>
</p>

<p>
  <a href="https://thanatosmoe.github.io/Lumio/"><strong>📖 Documentation</strong></a> ·
  <a href="https://github.com/thanatosmoe/Lumio/blob/main/CHANGELOG.md">Changelog</a> ·
  <a href="#why-lumio">Why Lumio</a> ·
  <a href="#supported-formats--physics">Formats &amp; Physics</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#contributing">Contributing</a>
</p>

</div>

---

**Lumio** transforms fragmented laboratory and fab instrument files (UV-Vis-NIR, PL/LED emission, Raman, FTIR, thin-film reflectance/transmittance, and 2D laser beam profiles) into a single validated, provenance-tracked intermediate representation (**`OpticsIR` v1.0**). From `OpticsIR`, Lumio runs mathematically auditable physics pipelines and exports self-contained offline HTML lab reports, Markdown summaries, publication-ready LaTeX `booktabs` tables, pure-vector SVG plots, and bounded JSON.

<p align="center">
  <img src="https://raw.githubusercontent.com/thanatosmoe/Lumio/main/docs/assets/webui_demo.png" alt="Lumio v0.5 offline local WebUI showing global multi-peak deconvolution sub-peaks, CIE 1931 horseshoe diagram, CRI Ra/R9, LER, and one-click HTML export" width="880">
  <br>
  <sub><strong>Lumio Local Offline WebUI</strong> (<code>lumio webui</code>) — global multi-peak deconvolution with sub-peak overlays, Shift+Drag ROI cropping, multi-spectrum compare, CIE 1931 horseshoe, CRI Ra/R9, LER, and one-click HTML/LaTeX/SVG export.</sub>
</p>

---

## Why Lumio?

Experimental spectroscopy workflows are routinely fragmented across proprietary desktop exports, ad-hoc notebook scripts, and fragile CSV parsers that silently drop physical units or overwrite raw measurements.

Lumio is built on four non-negotiable engineering principles:

- **Local-First & Privacy-Safe**: All parsing and analysis runs offline on your machine. Zero telemetry, zero accounts, zero silent uploads of proprietary lab or fab measurements.
- **Deterministic Physics Before AI**: Unit conversions, baseline subtraction, multi-peak deconvolution, CIE 1931 colorimetry, Tauc bandgap, and Fresnel TMM are strictly deterministic and auditable. AI/Agent workflows consume structured, bounded outputs rather than guessing physics from raw text.
- **Single Source of Truth (`OpticsIR` v1.0)**: Every instrument format parses into one strictly typed Pydantic v2 contract with immutable `raw` arrays, explicit physical `AxisSpec` units (missing units are flagged as `"unknown"` with a `DiagnosticWarning`—never silently guessed), and a full `ProvenanceStep` audit log.
- **Plugin-First & Lean Core**: Mandatory runtime dependencies are strictly limited to `numpy`, `scipy`, `pydantic`, and `typer`. Optional extras (`[plot]`, `[webui]`, `[mcp]`, `[imaging]`) are lazily imported only when invoked.

---

## Supported Formats & Physics

### Instrument Readers

| Reader ID | Instrument / Standard Format | Extensions |
| :--- | :--- | :--- |
| `bruker_opus` | Bruker OPUS Binary FTIR / NIR / Raman | `.0`, `.1`, `.2`, `.opus` |
| `renishaw_wdf` | Renishaw WiRE Binary WDF | `.wdf` |
| `thermo_spa` | Thermo Fisher OMNIC Binary SPA | `.spa` |
| `spc` | Galactic / Thermo / Grams Binary SPC (`0x4B` & legacy `0x4D`) | `.spc` |
| `jcamp` | JCAMP-DX ASCII & ASDF Compressed (`AFFN` / `SQZ` / `DIF` / `DUP`) | `.dx`, `.jdx`, `.jcamp` |
| `agilent_cary` | Agilent / Varian Cary WinUV Dual-Header CSV | `.csv` |
| `ocean_optics` | Ocean Insight / OceanView / SpectraSuite (incl. EU decimal commas) | `.txt`, `.sco`, `.scope` |
| `beam_image` | 2D Laser Beam Profile Images | `.png`, `.tiff`, `.tif`, `.bmp` |
| `delimited` | Thorlabs / Avantes / Generic CSV, TSV & ASCII | `.csv`, `.tsv`, `.txt`, `.dat`, `.asc` |

> Want to add a new vendor format? See the 3-file checklist in the [Reader Plugin Guide](https://thanatosmoe.github.io/Lumio/reader-guide/).

### Deterministic Processing & Rendering

| Domain | Capabilities | Verification & Accuracy Notes |
| :--- | :--- | :--- |
| **Spectral Units & ROI** | `nm` ↔ `um` ↔ `cm-1` ↔ `eV` ↔ `THz` (Raman shift requires `--excitation-nm`); `%T` ↔ `T` ↔ `Abs`, `%R` ↔ `R`; non-destructive ROI cropping (`--x-min`/`--x-max`) | Exact CODATA 2018/2022 SI constants (`hc/e = 1239.841984332 eV·nm`); monotonic re-sort with aligned Y & baseline |
| **Baseline & Norm** | ALS (Eilers & Boelens), AirPLS, Iteratively Reweighted Polynomial; `max` / `minmax` / `area` / `zscore` normalization | Sparse $O(N)$ banded solver (`scipy.sparse.linalg.spsolve`); $>95\%$ RMSE recovery on synthetic baselines |
| **Smoothing** | Savitzky-Golay, 1D Gaussian convolution | Explicit window/signal-length validation via `InsufficientSignalError` |
| **Peaks & Deconvolution** | Single-peak & **global multi-peak deconvolution** (`--deconvolve`) for Gaussian, Lorentzian, and Voigt with relative area % | Overlapping $0.8\times\text{FWHM}$ doublets recovered to $<2\%$ area fraction error; sub-peak SVG & WebUI overlay |
| **Colorimetry & LER** | CIE 1931 2° $(x, y)$, CIE 1976 $(u', v')$, Planckian CCT & $\Delta uv$, CIE 13.3 **CRI ($R_a$, $R_9$)**, **LER (lm/W)**, **excitation purity**, $\lambda_p$, $\lambda_c$, $\lambda_d$ | Verified against CIE D65 ($R_a = 100.0$, $R_9 = 100.0$), 3000 K blackbody, and 555 nm ($\text{LER} = 683\,\text{lm/W}$) |
| **Bandgap** | Tauc plot optical bandgap $E_g$ (`direct_allowed`, `indirect_allowed`) | Automatic rising-edge linear regression + $R^2$ & energy fit window |
| **2D Laser Beam** | Rotated 2D elliptical Gaussian fit ($1/e^2$ diameter, FWHM, ellipticity, angle) | Sub-1% width recovery on synthetic rotated Gaussian beams; optional `pixel_size_um` calibration |
| **Thin-Film TMM** | Exact $2\times 2$ Fresnel TMM with **Cauchy & Sellmeier dispersion**, material presets (`SiO2`, `TiO2`, `Si3N4`, `BK7`, `Si`) & joint Cauchy fitting | Verified against bare Fresnel limit, lossless $R+T=1$, quarter-wave AR zero, and $<1\%$ dispersive thickness recovery |
| **Batch & Rendering** | Multi-spectrum `compare()` overlay & tables; **self-contained offline HTML lab reports**, Markdown, LaTeX `booktabs`, pure-SVG (1D, sub-peaks, 2D heatmaps, CIE horseshoe), JSON | Validated XML SVG & zero-CDN HTML reports with zero `matplotlib` requirement |

---

## Installation

Lumio requires **Python 3.11+**. Install directly from PyPI as `lumio-optics` (the Python module is `import lumio` and the CLI command is `lumio`):

```bash
# Core CLI & Python SDK (numpy, scipy, pydantic, typer)
pip install lumio-optics

# With offline local WebUI & 2D laser beam imaging support
pip install "lumio-optics[webui,imaging]"

# Or launch the local offline WebUI with zero permanent install via uvx:
uvx --from "lumio-optics[webui,imaging]" lumio webui
```

<details>
<summary><strong>Optional extras &amp; source install</strong></summary>

| Extra | Packages | Purpose |
| :--- | :--- | :--- |
| `[webui]` | `fastapi`, `uvicorn`, `python-multipart` | Offline interactive local WebUI (`lumio webui`) |
| `[imaging]` | `pillow`, `tifffile` | 2D laser beam profile image readers (`.png`, `.tiff`) |
| `[mcp]` | `mcp>=1.0` | Stdio MCP server for AI agents (`lumio mcp`) |
| `[plot]` | `matplotlib>=3.8` | Optional raster PNG / PDF figure export (pure SVG works without this) |
| `[dev,test]` | `ruff`, `pytest`, `httpx` | Linting, formatting, and test suite |

```bash
git clone https://github.com/thanatosmoe/Lumio.git
cd Lumio
uv venv .venv && uv pip install -e ".[dev,test,webui,mcp,imaging]"
```

</details>

---

## Quickstart

### 1. Command-Line Interface (`lumio`)

```bash
# List all registered instrument readers and supported extensions
lumio readers

# Fast format detection, instrument metadata, and axis bounds (no raw array flood)
lumio inspect samples/led_ocean.txt

# Global multi-peak deconvolution + CIE/CRI/LER inside an ROI -> standalone offline HTML report
lumio parse samples/led_ocean.txt --x-min 410 --x-max 680 --baseline als --deconvolve --cie -o report.html

# Export pure-vector SVG figure, booktabs LaTeX table, or bounded AI-ready JSON summary
lumio parse samples/led_ocean.txt --baseline als --deconvolve --cie -o led.svg
lumio parse samples/uvvis_bandgap.csv --bandgap direct_allowed -o bandgap.tex
lumio parse samples/led_ocean.txt --baseline als --peaks --cie --summary-only --output-format json

# Compare multiple spectra side-by-side (normalized overlay SVG or Markdown/CSV/LaTeX table)
lumio compare sample_a.txt sample_b.txt --normalize max --peaks --cie -o overlay.svg

# Exact CODATA format & physical unit conversion (.spc -> .csv in eV)
lumio convert samples/ftir_sample.spc -o ftir_ev.csv --x-unit eV

# Launch offline local interactive WebUI or bounded stdio MCP server
lumio webui --host 127.0.0.1 --port 7860
lumio mcp
```

<details>
<summary><strong>MCP client configuration snippet (Claude Desktop / Cursor / Antigravity)</strong></summary>

```json
{
  "mcpServers": {
    "lumio": {
      "command": "uvx",
      "args": ["--from", "lumio-optics[mcp]", "lumio", "mcp"]
    }
  }
}
```

</details>

### 2. Python SDK (`lumio`)

```python
from lumio import convert, inspect, parse

# 1. Inspect metadata & detected reader without running heavy processing
info = inspect("samples/led_ocean.txt")
print(info["detection"])  # {'reader': 'ocean_optics', 'confidence': 1.0, ...}

# 2. Parse and run deterministic physics pipeline (with ROI & multi-peak deconvolution)
result = parse(
    "samples/led_ocean.txt",
    x_range=(410.0, 680.0),
    baseline="als",
    deconvolve=True,
    deconv_model="gaussian",
    colorimetry=True,
)

# 3. Consume typed metrics or export publication artifacts
print(f"CCT = {result.colorimetry.cct_k:.1f} K, LER = {result.colorimetry.ler_lm_per_w:.1f} lm/W")
result.save_html("out/led_report.html")
result.save_latex("out/led_table.tex")
result.save_svg("out/led_plot.svg")
result.save_json("out/led_summary.json", include_arrays=False)

# 4. Lossless unit & format conversion
convert("samples/ftir_sample.spc", "out/ftir_ev.csv", x_unit="eV")
```

---

## Architecture

Lumio enforces a strict one-way layered architecture with zero import-time side effects:

```mermaid
flowchart LR
    A["Raw Instrument Files<br/>.wdf / .spa / .spc / .0 / .jdx / .csv / .txt / .tiff"] --> B["lumio.readers<br/>Sniff &amp; Static Registry"]
    B --> C["lumio.schema<br/>Immutable OpticsIR v1.0"]
    C --> D["lumio.processing<br/>Units · Baseline · Deconv<br/>CIE/LER · Tauc · TMM · 2D Beam"]
    D --> E["lumio.render<br/>HTML · Markdown · LaTeX · SVG · JSON"]
    E --> F["lumio.api<br/>SDK · CLI · WebUI · MCP"]
```

- **Strict One-Way Dependency Flow**: `schema → readers → processing → render → api → cli / webui / mcp`
- **Immutable Raw Data**: `OpticsIR.raw` is a frozen `SignalSeries`; every processor returns a new copy and appends a `ProvenanceStep`.
- **Zero Side-Effect Imports**: `import lumio` never imports `matplotlib`, `fastapi`, `mcp`, `PIL`, `torch`, or `typer`.

---

## Contributing

Contributions—especially new instrument `Reader` plugins, minimal sanitized test fixtures (`< 50 KB`), and analytical physics tests—are warmly welcomed!

- Contribution workflow, lint/test commands & PR checklist: [CONTRIBUTING.md](https://github.com/thanatosmoe/Lumio/blob/main/CONTRIBUTING.md)
- Adding an instrument Reader in 3 files: [Reader Plugin Guide](https://thanatosmoe.github.io/Lumio/reader-guide/)

---

## Citation

If Lumio supports your laboratory workflow or scientific publication, you can cite it as:

```bibtex
@software{lumio2026,
  title   = {Lumio: Local-first parsing and deterministic analysis infrastructure for spectroscopic and optoelectronic data},
  author  = {Lumio Contributors},
  year    = {2026},
  version = {0.5.0},
  url     = {https://github.com/thanatosmoe/Lumio},
  license = {Apache-2.0}
}
```

## License

Licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
