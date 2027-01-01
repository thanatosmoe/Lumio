"""Tests for JSON, Markdown, booktabs LaTeX, and pure-SVG renderers."""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET

from lumio.processing import apply_baseline_als, compute_colorimetry, detect_and_fit_peaks
from lumio.render import render_json, render_latex, render_markdown, render_svg
from lumio.schema import AxisSpec, InstrumentMetadata, OpticsIR, SignalSeries, SourceInfo


def _make_led_ir() -> OpticsIR:
    xs = tuple(380.0 + 2.0 * i for i in range(201))
    ys = tuple(
        20.0
        + 900.0 * math.exp(-0.5 * ((x - 450.0) / 10.0) ** 2)
        + 650.0 * math.exp(-0.5 * ((x - 565.0) / 45.0) ** 2)
        for x in xs
    )
    ir = OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(
            file_name="white_led_test.txt", reader="ocean_optics", sha256="c" * 64, bytes=4096
        ),
        instrument=InstrumentMetadata(
            vendor="Ocean Insight", model="USB4000", integration_time_ms=12.5
        ),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm"),
            y_axis=AxisSpec(label="Intensity", unit="counts"),
            x=xs,
            y=ys,
        ),
    )
    ir = apply_baseline_als(ir, lam=1e6, p=0.01)
    ir = detect_and_fit_peaks(ir, model="gaussian")
    ir = compute_colorimetry(ir)
    return ir


def test_render_json_full_and_summary() -> None:
    ir = _make_led_ir()

    full_obj = json.loads(render_json(ir, include_arrays=True))
    assert len(full_obj["raw"]["x"]) == 201
    assert len(full_obj["processed"]["y"]) == 201

    summary_obj = json.loads(render_json(ir, include_arrays=False))
    assert "x" not in summary_obj["raw"]
    assert summary_obj["raw"]["point_count"] == 201
    assert len(summary_obj["peaks"]) == 2
    assert summary_obj["colorimetry"]["cct_k"] is not None


def test_render_markdown_contains_all_sections() -> None:
    ir = _make_led_ir()
    md = render_markdown(ir)
    assert "# Lumio Analysis Report" in md
    assert "white_led_test.txt" in md
    assert "## 2. Detected & Fitted Peaks" in md
    assert "## CIE 1931 2° Colorimetry" in md
    assert "## Processing Provenance" in md
    assert "USB4000" in md


def test_render_latex_booktabs_and_escaping() -> None:
    ir = _make_led_ir()
    tex = render_latex(ir)
    assert r"\toprule" in tex
    assert r"\midrule" in tex
    assert r"\bottomrule" in tex
    # Underscores in filename must be escaped
    assert r"white\_led\_test.txt" in tex
    assert "CIE 1931" in tex


def test_render_svg_valid_xml_with_overlays() -> None:
    ir = _make_led_ir()
    svg = render_svg(ir)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "CIE (" in svg
    assert "Baseline" in svg
    assert "Processed" in svg
