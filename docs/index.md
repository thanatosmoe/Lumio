---
hide:
  - navigation
  - toc
---

<div class="lumio-home">

<section class="lumio-hero">
  <h1 class="lumio-hero-title">
    Deterministic physics for<br/>
    <span class="lumio-gradient-text">spectroscopic &amp; optical data.</span>
  </h1>

  <p class="lumio-hero-sub">
    Parse fragmented vendor instrument files into one immutable, provenance-tracked schema
    (<code>OpticsIR</code> v1.0), run mathematically auditable optical pipelines, and export
    Markdown reports, LaTeX tables, vector SVGs, or bounded JSON—100% offline.
  </p>

  <div class="lumio-cta-row">
    <a class="lumio-btn lumio-btn-primary" href="getting-started/quickstart/">Get Started →</a>
    <a class="lumio-btn lumio-btn-secondary" href="getting-started/webui/">Explore Local WebUI</a>
    <a class="lumio-btn lumio-btn-secondary" href="https://github.com/thanatosmoe/Lumio">GitHub</a>
  </div>

  <div class="lumio-install-pill notranslate" translate="no">
    <span class="prompt">$</span>
    <code>pip install "lumio-optics[webui,imaging]" &amp;&amp; lumio webui</code>
  </div>

  <div class="lumio-window">
    <div class="lumio-window-bar">
      <div class="lumio-window-dots">
        <i style="background:#ef4444"></i>
        <i style="background:#f59e0b"></i>
        <i style="background:#22c55e"></i>
      </div>
      <div class="lumio-window-url">127.0.0.1:7860 · Lumio Local Offline Workbench</div>
      <div style="width:42px"></div>
    </div>
    <img src="assets/webui_demo.png" alt="Lumio v0.4 Local Offline WebUI showing spectrum fitting, CRI Ra/R9, and CIE 1931 chromaticity horseshoe" />
  </div>
</section>

<section class="lumio-section">
  <div class="lumio-section-head">
    <div class="lumio-section-eyebrow">Built for Real Labs &amp; Fabs</div>
    <h2>One architecture from raw instrument bytes to paper-ready results</h2>
    <p>Strictly layered, zero import-time side effects, and verified against analytical physical ground truth.</p>
  </div>

  <div class="lumio-bento">
    <div class="lumio-card">
      <div class="lumio-card-icon notranslate" translate="no">λ</div>
      <h3>Exact CODATA &amp; Deconvolution</h3>
      <p>Lossless <code translate="no">nm ↔ um ↔ cm-1 ↔ eV ↔ THz</code> conversions, sparse O(N) ALS/AirPLS baselines, and global Gaussian, Lorentzian, and Voigt multi-peak deconvolution.</p>
    </div>

    <div class="lumio-card">
      <div class="lumio-card-icon notranslate" translate="no">CIE</div>
      <h3>Colorimetry, CRI &amp; LER</h3>
      <p>CIE 1931 2° <code translate="no">(x, y)</code>, exact Planckian CCT &amp; Δuv, CIE 13.3 CRI (<code translate="no">Ra = 99.97</code> on D65), LER (lm/W), purity, and standalone vector CIE horseshoe diagrams.</p>
    </div>

    <div class="lumio-card">
      <div class="lumio-card-icon notranslate" translate="no">Eg</div>
      <h3>Semiconductors &amp; Thin Films</h3>
      <p>Automated Tauc plot bandgap extrapolation (direct &amp; indirect allowed) plus dispersive Cauchy/Sellmeier 2×2 Fresnel Transfer-Matrix Method (TMM) fitting.</p>
    </div>

    <div class="lumio-card">
      <div class="lumio-card-icon notranslate" translate="no">2D</div>
      <h3>Laser Beam Profiling</h3>
      <p>Rotated 2D elliptical Gaussian fitting for <code translate="no">.png</code> / <code translate="no">.tiff</code> beam images—sub-1% <code translate="no">1/e²</code> diameter, FWHM, ellipticity, and μm pitch calibration.</p>
    </div>

    <div class="lumio-card">
      <div class="lumio-card-icon notranslate" translate="no">IR</div>
      <h3>Immutable OpticsIR v1.0</h3>
      <p>Raw arrays stay frozen after ingestion—even across ROI cropping. Missing units emit <code translate="no">DiagnosticWarning</code>, and every stage logs a <code translate="no">ProvenanceStep</code>.</p>
    </div>

    <div class="lumio-card">
      <div class="lumio-card-icon notranslate" translate="no">UI</div>
      <h3>CLI · SDK · WebUI · MCP</h3>
      <p>One execution facade powering Python scripts, Typer CLI, an air-gapped local WebUI with offline HTML reports, and a zero-stdout-pollution MCP server.</p>
    </div>
  </div>
</section>

<section class="lumio-section">
  <div class="lumio-section-head">
    <div class="lumio-section-eyebrow">Multi-Vendor Ingestion</div>
    <h2>Native readers for real laboratory formats</h2>
    <p>Conservative magic-byte &amp; header sniffing with a static priority registry.</p>
  </div>

  <div class="lumio-formats-strip">
    <span class="lumio-format-pill"><code translate="no">.0 / .opus</code> Bruker OPUS</span>
    <span class="lumio-format-pill"><code translate="no">.wdf</code> Renishaw WiRE</span>
    <span class="lumio-format-pill"><code translate="no">.spa</code> Thermo OMNIC</span>
    <span class="lumio-format-pill"><code translate="no">.spc</code> Galactic / Thermo (0x4B &amp; 0x4D)</span>
    <span class="lumio-format-pill"><code translate="no">.jdx / .dx</code> JCAMP-DX &amp; ASDF</span>
    <span class="lumio-format-pill"><code translate="no">.csv</code> Agilent Cary WinUV</span>
    <span class="lumio-format-pill"><code translate="no">.txt</code> Ocean Insight / OceanView</span>
    <span class="lumio-format-pill"><code translate="no">.png / .tiff</code> 2D Laser Beam</span>
    <span class="lumio-format-pill"><code translate="no">.csv / .tsv</code> Delimited Fallback</span>
  </div>
</section>

<section class="lumio-section">
  <div class="lumio-section-head">
    <div class="lumio-section-eyebrow">Reproducible Workflow</div>
    <h2>Inspect, fit, compare, and export in seconds</h2>
    <p>Switch effortlessly between single-spectrum analysis and multi-sample batch comparisons.</p>
  </div>

  <div class="lumio-split">
    <div markdown="1">

```python
from lumio import compare, parse

# 1. Deterministic single-spectrum pipeline
res = parse(
    "samples/led_ocean.txt",
    baseline="als",
    find_peaks=True,
    peak_model="gaussian",
    colorimetry=True,
)
res.save("out/led_report.md")
res.save("out/led_plot.svg")

# 2. Multi-sample overlay & summary table
batch = compare(
    ["cool_led.txt", "warm_led.csv"],
    normalize="max",
    find_peaks=True,
    colorimetry=True,
)
batch.save("out/overlay.svg")
batch.save("out/summary.tex")
```

    </div>
    <div class="lumio-metric-panel">
      <div>
        <div class="lumio-section-eyebrow" style="text-align:left">Verified Physics Gates</div>
        <div style="font-weight:700;font-size:0.95rem;margin-bottom:0.4rem">Analytical Ground-Truth Benchmarks</div>
        <div style="font-size:0.76rem;color:var(--lumio-muted);line-height:1.55">
          Every release passes 55 automated unit &amp; physics regression tests with zero lazy-import leakage.
        </div>
      </div>
      <div class="lumio-stat-grid">
        <div class="lumio-stat">
          <div class="lumio-stat-k">CIE D65 Gate</div>
          <div class="lumio-stat-v">Ra 99.97 · 6504 K</div>
        </div>
        <div class="lumio-stat">
          <div class="lumio-stat-k">2D Beam Fit</div>
          <div class="lumio-stat-v">&lt; 1% 1/e² error</div>
        </div>
        <div class="lumio-stat">
          <div class="lumio-stat-k">TMM Thickness</div>
          <div class="lumio-stat-v">R + T = 1.0000</div>
        </div>
        <div class="lumio-stat">
          <div class="lumio-stat-k">Core Deps</div>
          <div class="lumio-stat-v">4 lean packages</div>
        </div>
      </div>
    </div>
  </div>
</section>

</div>
