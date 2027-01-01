# Python SDK Reference

Import top-level functions directly from `lumio` (guaranteed zero import-time side effects; optional extras are never loaded on `import lumio`):

```python
from lumio import (
    BatchComparisonResult,
    LumioError,
    OpticsIR,
    ParseResult,
    PipelineConfig,
    compare,
    convert,
    inspect,
    list_readers,
    parse,
)
```

## Core Facade Functions

### `inspect(path, *, reader=None, x_unit=None, y_unit=None, excitation_wavelength_nm=None, pixel_size_um=None)`

Returns a bounded summary `dict` containing `detection`, `source`, `instrument`, `raw` (or `beam_image`) bounds, and `warnings` without running heavy fitting.

### `parse(path, ...)` -> `ParseResult`

Parses `path` into an immutable `OpticsIR` and runs any requested deterministic pipeline stages:

```python
result = parse(
    "samples/led_ocean.txt",
    baseline="als",
    smooth="savgol",
    normalize="none",
    find_peaks=True,
    peak_model="voigt",
    colorimetry=True,
)

# Direct typed metric access
for pk in result.peaks:
    print(pk.center, pk.fwhm, pk.r_squared)
print(result.colorimetry.cct_k, result.colorimetry.cri_ra, result.colorimetry.cri_r9)

# Rendering & export helpers
md_text = result.to_markdown()
tex_text = result.to_latex()
svg_text = result.to_svg()
cie_svg = result.to_cie_svg()
summary_json = result.to_json(include_arrays=False)

result.save("out/report.md")
result.save_csv("out/processed.csv")
```

### `compare(paths, ...)` -> `BatchComparisonResult`

Runs a shared pipeline across a sequence of spectral files and exposes `.rows()`, `.to_markdown()`, `.to_csv()`, `.to_latex()`, `.to_json()`, `.to_svg()`, and `.save(path)`.

### `convert(input_path, output_path, *, x_unit=None, y_unit=None, ...)` -> `Path`

Parses, applies exact CODATA / optical unit conversions, and writes `.csv`, `.tsv`, `.json`, `.md`, `.tex`, or `.svg`.

## Lower-Level Composable Processors

For custom research scripts, import pure functions directly from `lumio.processing`:

```python
import numpy as np
from lumio.processing import (
    apply_baseline_als,
    apply_normalize,
    apply_smooth_savgol,
    compute_colorimetry,
    compute_tauc_bandgap,
    compute_tmm_spectrum,
    convert_x_axis,
    detect_and_fit_peaks,
    fit_beam_gaussian_2d,
    fit_thin_film_thickness,
)

wl = np.linspace(400.0, 800.0, 201)
R, T = compute_tmm_spectrum(wl, [(1.38, 100.0), (2.15, 220.0)], n_substrate=1.52, angle_deg=30.0)
```
