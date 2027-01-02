# Local Offline WebUI

Lumio ships a self-contained, offline-capable local WebUI powered by FastAPI and pure HTML/CSS/JavaScript with **zero external CDN dependencies**—safe for air-gapped laboratory machines.

![Lumio Local Offline WebUI](../assets/webui_demo.png)

## Launching the WebUI

```bash
pip install "lumio-optics[webui,imaging]"
lumio webui --host 127.0.0.1 --port 7860
```

Then open **http://127.0.0.1:7860** in your browser.

## Key Capabilities

- **Single-File & Multi-File Drag-and-Drop**:
  - Drop **1 file** to inspect metadata, fit peaks, compute CIE/CRI, Tauc bandgap, 2D laser beam profiles, or Thin-Film TMM thickness.
  - Drop **2 or more files** to automatically enter **Multi-Spectrum Overlay Comparison** mode with synchronized curve plotting and a multi-sample summary table.
- **Built-in Demo Samples**: One-click sample switcher in the top header (`led_ocean.txt`, `raman_polystyrene.jdx`, `uvvis_bandgap.csv`, `ftir_sample.spc`, `laser_beam_spot.png`).
- **Interactive Spectrum Canvas & ROI**:
  - Hover anywhere to inspect live `(x, y)` coordinates with crosshair snap;
  - Scroll mouse wheel to zoom into spectral regions, **Shift + Drag** across the plot to select an analysis ROI (`x_min`–`x_max`), and click **Reset Zoom / ROI** to restore full range.
- **Global Multi-Peak Deconvolution**: Toggle **Global Multi-Peak Deconvolution** to simultaneously fit overlapping peaks, render individual dashed sub-peak components + composite envelope on the canvas, and display relative Area % in the table.
- **Unit, Material & Calibration Overrides**: Expand **Unit Overrides & Calibration** or **Thin-Film TMM Fit (Dispersive)** in the sidebar to set `Source X/Y Unit`, `Excitation (nm)`, `Pixel Pitch (μm)`, or built-in optical dispersion presets (`SiO2`, `TiO2`, `Si3N4`, `BK7`, `Si`).
- **Live CIE 1931 Chromaticity Horseshoe & Photometry**: Enabling CIE colorimetry renders `CRI Ra / R9`, **LER (lm/W)**, excitation purity cards, and the live CIE 1931 horseshoe diagram with Planckian locus.
- **One-Click Exports**: Export standalone offline `.html` lab reports plus `.md`, `.csv`, `.json`, `.tex`, and `.svg` directly from the top toolbar.
