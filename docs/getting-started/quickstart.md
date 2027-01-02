# Installation & Quickstart

Lumio requires **Python 3.11+**. We recommend [`uv`](https://docs.astral.sh/uv/) for fast, reproducible local environments.

## Installation

=== "pip (PyPI)"

    ```bash
    # Core CLI & Python SDK (imports as `lumio`)
    pip install lumio-optics

    # With local offline WebUI & 2D laser beam imaging
    pip install "lumio-optics[webui,imaging]"
    ```

=== "uv (Recommended)"

    ```bash
    uv pip install "lumio-optics[webui,mcp,imaging]"
    ```

=== "From Source"

    ```bash
    git clone https://github.com/thanatosmoe/Lumio.git
    cd Lumio
    uv venv .venv
    uv pip install -e ".[webui,mcp,imaging,dev,test]"
    ```

### Optional Extras

| Extra | Packages | Capability |
| :--- | :--- | :--- |
| `[webui]` | `fastapi`, `uvicorn`, `python-multipart` | Offline interactive local WebUI (`lumio webui`) |
| `[mcp]` | `mcp>=1.0` | Stdio MCP server for AI agents (`lumio mcp`) |
| `[imaging]` | `pillow`, `tifffile` | 2D laser beam profile image readers (`.png`, `.tiff`, `.bmp`) |
| `[plot]` | `matplotlib>=3.8` | Optional raster PNG / PDF export (pure SVG works without this) |
| `[docs]` | `mkdocs`, `mkdocs-material` | Local documentation site build |
| `[dev,test]` | `ruff`, `pytest`, `httpx` | Linting, formatting, and test suite |

---

## 30-Second CLI Quickstart

```bash
# 1. List registered instrument format readers
lumio readers

# 2. Fast metadata, format detection, and axis summary
lumio inspect samples/led_ocean.txt

# 3. Analyze white LED spectrum: ALS baseline + Gaussian peaks + CIE 1931 + CRI Ra/R9
lumio parse samples/led_ocean.txt --baseline als --peaks --cie -o report.md

# 4. Export publication-ready vector SVG (no matplotlib required)
lumio parse samples/led_ocean.txt --baseline als --peaks --cie -o led.svg

# 5. Estimate semiconductor Tauc bandgap and export booktabs LaTeX table
lumio parse samples/uvvis_bandgap.csv --bandgap direct_allowed -o bandgap.tex

# 6. Exact CODATA format & physical unit conversion (.spc -> .csv in eV)
lumio convert samples/ftir_sample.spc -o ftir_ev.csv --x-unit eV
```

## Python SDK Quickstart

```python
from lumio import convert, inspect, parse

# Fast metadata inspection without running heavy processing
info = inspect("samples/led_ocean.txt")
print(info["detection"])

# Deterministic analysis pipeline
result = parse(
    "samples/led_ocean.txt",
    baseline="als",
    smooth="savgol",
    find_peaks=True,
    peak_model="gaussian",
    colorimetry=True,
)

print(f"CCT = {result.colorimetry.cct_k:.1f} K, Ra = {result.colorimetry.cri_ra:.1f}")
result.save_markdown("out/led_report.md")
result.save_svg("out/led.svg")
result.save_json("out/led_summary.json", include_arrays=False)

# Lossless unit & format conversion
convert("samples/ftir_sample.spc", "out/ftir_ev.csv", x_unit="eV")
```
