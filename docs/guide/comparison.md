# Multi-Spectrum Batch Comparison

Compare multiple spectral measurements (e.g. power-dependent PL, temperature series, cool vs. warm LED recipes, or multi-sample UV-Vis films) using a unified pipeline, tabular summary export, and colorblind-safe Okabe-Ito overlay SVG.

## CLI Usage

```bash
# Export an overlaid multi-curve SVG plot
lumio compare led_cool.txt led_warm.csv --normalize max --peaks --cie -o overlay.svg

# Export a Markdown, CSV, LaTeX, or JSON side-by-side metrics table
lumio compare led_cool.txt led_warm.csv --normalize max --peaks --cie -o comparison.md
lumio compare led_cool.txt led_warm.csv --normalize max --peaks --cie -o comparison.csv
lumio compare led_cool.txt led_warm.csv --normalize max --peaks --cie -o comparison.tex
```

## Python SDK Usage

```python
from lumio import compare

batch = compare(
    ["samples/led_ocean.txt", "warm_led.csv"],
    normalize="max",
    find_peaks=True,
    colorimetry=True,
)

# Structured Python rows
for row in batch.rows():
    print(row["file_name"], row["primary_peak"], row["cct_k"], row["cri_ra"])

# Export reports & overlay figure
batch.save("out/comparison.md")
batch.save("out/comparison.csv")
batch.save("out/comparison.tex")
batch.save("out/overlay.svg")
```

## WebUI Drag-and-Drop Overlay

In `lumio webui`, drop **2 or more spectral files** simultaneously into the top-left dropzone to automatically switch into multi-spectrum overlay mode with interactive zooming, comparison table, and one-click exports.
