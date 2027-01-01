"""Regression and integration tests for Lumio v0.4 features.

Covers:
- CIE 13.3-1995 CRI (Ra & R9) analytical accuracy on D65 & 3000 K blackbody
- Spectral intensity normalization (max, minmax, area, zscore)
- Reader hardening: Ocean European decimal commas, JCAMP-DX ASDF (SQZ/DIF/DUP), legacy 0x4D SPC
- CIE 1931 chromaticity horseshoe SVG renderer
- Multi-spectrum batch comparison (SDK compare(), CLI lumio compare, WebUI /api/compare)
"""

from __future__ import annotations

import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from lumio import compare, parse
from lumio.cli import app
from lumio.processing import apply_normalize, compute_colorimetry
from lumio.processing.colorimetry import _planckian_spd_1nm
from lumio.readers import JcampReader, OceanOpticsReader, SpcReader, resolve_reader
from lumio.render import render_cie_diagram_svg
from lumio.schema import AxisSpec, OpticsIR, SignalSeries, SourceInfo
from tests.unittest.test_processing_physics import _CIE_D65_5NM

SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"
runner = CliRunner()


def test_cie13_3_cri_ra_r9_analytical_accuracy() -> None:
    # 1. CIE D65 standard illuminant must yield Ra ~ 100 and R9 ~ 100
    d65 = np.asarray(_CIE_D65_5NM, dtype=np.float64)
    ir_d65 = OpticsIR(
        source=SourceInfo(file_name="d65.csv", reader="delimited", sha256="1" * 64, bytes=512),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm"),
            y_axis=AxisSpec(label="Irradiance", unit="irradiance"),
            x=tuple(float(v) for v in d65[:, 0]),
            y=tuple(float(v) for v in d65[:, 1]),
        ),
    )
    c_d65 = compute_colorimetry(ir_d65).colorimetry
    assert c_d65 is not None
    assert c_d65.cri_ra is not None and abs(c_d65.cri_ra - 100.0) < 0.5
    assert c_d65.cri_r9 is not None and abs(c_d65.cri_r9 - 100.0) < 1.0

    # 2. 3000 K Planckian blackbody must yield Ra == 100 and R9 == 100
    wl = np.arange(380.0, 781.0, 1.0, dtype=np.float64)
    bb = _planckian_spd_1nm(3000.0)
    ir_bb = OpticsIR(
        source=SourceInfo(file_name="bb3000.csv", reader="delimited", sha256="2" * 64, bytes=512),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm"),
            y_axis=AxisSpec(label="Irradiance", unit="irradiance"),
            x=tuple(float(v) for v in wl),
            y=tuple(float(v) for v in bb),
        ),
    )
    c_bb = compute_colorimetry(ir_bb).colorimetry
    assert c_bb is not None
    assert c_bb.cri_ra is not None and abs(c_bb.cri_ra - 100.0) < 0.2
    assert c_bb.cri_r9 is not None and abs(c_bb.cri_r9 - 100.0) < 0.2

    # 3. CIE horseshoe SVG is valid XML containing polygon & measured point
    led = parse(SAMPLES_DIR / "led_ocean.txt", colorimetry=True)
    assert led.colorimetry is not None
    assert led.colorimetry.cri_ra is not None and 50.0 < led.colorimetry.cri_ra < 85.0
    svg = render_cie_diagram_svg(led.ir)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "polygon" in svg and "polyline" in svg


def test_spectral_normalization_methods() -> None:
    x = np.linspace(400.0, 600.0, 101)
    y = 20.0 + 180.0 * np.exp(-0.5 * ((x - 500.0) / 15.0) ** 2)
    ir = OpticsIR(
        source=SourceInfo(file_name="norm.csv", reader="delimited", sha256="3" * 64, bytes=256),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm"),
            y_axis=AxisSpec(label="Intensity", unit="counts"),
            x=tuple(float(v) for v in x),
            y=tuple(float(v) for v in y),
        ),
    )

    ir_max = apply_normalize(ir, method="max")
    assert ir_max.processed is not None
    assert max(ir_max.processed.y) == pytest.approx(1.0, rel=1e-12)
    assert ir_max.raw is not None and max(ir_max.raw.y) == pytest.approx(200.0, rel=1e-6)

    ir_mm = apply_normalize(ir, method="minmax")
    assert ir_mm.processed is not None
    assert min(ir_mm.processed.y) == pytest.approx(0.0, abs=1e-12)
    assert max(ir_mm.processed.y) == pytest.approx(1.0, abs=1e-12)

    ir_area = apply_normalize(ir, method="area")
    assert ir_area.processed is not None
    area = float(np.trapezoid(np.abs(ir_area.processed.y), ir_area.processed.x))
    assert area == pytest.approx(1.0, rel=1e-12)

    ir_z = apply_normalize(ir, method="zscore")
    assert ir_z.processed is not None
    assert float(np.mean(ir_z.processed.y)) == pytest.approx(0.0, abs=1e-12)
    assert float(np.std(ir_z.processed.y)) == pytest.approx(1.0, rel=1e-12)


def test_reader_hardening_european_ocean_jcamp_asdf_and_legacy_spc(tmp_path: Path) -> None:
    # 1. Ocean Optics with European decimal commas
    eu_ocean = tmp_path / "eu_ocean.txt"
    eu_ocean.write_text(
        "SpectraSuite Data File\n"
        "Integration Time (usec): 10000\n"
        ">>>>>Begin Spectral Data<<<<<\n"
        "400,50\t12,25\n"
        "450,75\t345,80\n"
        "500,00\t22,10\n",
        encoding="utf-8",
    )
    ir_eu = OceanOpticsReader().read(eu_ocean)
    assert ir_eu.raw is not None
    assert ir_eu.raw.x == pytest.approx((400.5, 450.75, 500.0))
    assert ir_eu.raw.y == pytest.approx((12.25, 345.8, 22.1))

    # 2. JCAMP-DX ASDF compressed (SQZ + DIF + DUP with line checkpoint deduplication)
    # Line 1: X=100, Y0=100 (A00), +10 (J0), +10 (dup T -> 2 times total -> 110, 120), -5 (n -> 115)
    # Line 2: X=130, checkpoint Y=115 (A15), +5 (N -> 120), +0 (% -> 120)
    asdf_jdx = tmp_path / "compressed.jdx"
    asdf_jdx.write_text(
        "##TITLE=ASDF DIFDUP Test\n"
        "##JCAMP-DX=4.24\n"
        "##XUNITS=1/CM\n"
        "##YUNITS=ABSORBANCE\n"
        "##XFACTOR=1.0\n"
        "##YFACTOR=0.01\n"
        "##FIRSTX=100.0\n"
        "##LASTX=150.0\n"
        "##DELTAX=10.0\n"
        "##NPOINTS=6\n"
        "##XYDATA=(X++(Y..Y))\n"
        "100 A00J0Tn\n"
        "130 A15N%\n"
        "##END=\n",
        encoding="utf-8",
    )
    ir_asdf = JcampReader().read(asdf_jdx)
    assert ir_asdf.raw is not None
    assert ir_asdf.raw.point_count == 6
    assert ir_asdf.raw.y == pytest.approx((1.00, 1.10, 1.20, 1.15, 1.20, 1.20))

    # 3. Legacy Galactic SPC 0x4D (224-byte header + 32-byte subheader + float32 Y)
    old_spc = tmp_path / "legacy_4d.spc"
    hdr = bytearray(224)
    hdr[0] = 0
    hdr[1] = 0x4D
    struct.pack_into("<h", hdr, 2, -128)  # IEEE float32
    struct.pack_into("<fff", hdr, 4, 5.0, 400.0, 800.0)
    struct.pack_into("<BB", hdr, 16, 3, 2)  # nm, absorbance
    sub = bytearray(32)
    y_vals = [0.1, 0.4, 0.9, 0.3, 0.05]
    old_spc.write_bytes(bytes(hdr) + bytes(sub) + struct.pack("<5f", *y_vals))

    reader, conf = resolve_reader(old_spc)
    assert reader.id == "spc" and conf >= 0.85
    ir_old = SpcReader().read(old_spc)
    assert ir_old.raw is not None
    assert ir_old.raw.x == pytest.approx((400.0, 500.0, 600.0, 700.0, 800.0))
    assert ir_old.raw.y == pytest.approx(tuple(y_vals), rel=1e-5)


def test_batch_compare_sdk_cli_and_webui(tmp_path: Path) -> None:
    # Create a slightly shifted second LED spectrum for realistic multi-sample comparison
    led1 = SAMPLES_DIR / "led_ocean.txt"
    led2 = tmp_path / "led_warm.csv"
    wl = np.linspace(380.0, 780.0, 201)
    y2 = 2200.0 * np.exp(-0.5 * ((wl - 452.0) / 10.0) ** 2) + 3600.0 * np.exp(
        -0.5 * ((wl - 595.0) / 52.0) ** 2
    )
    led2.write_text(
        "Wavelength (nm),Intensity (counts)\n"
        + "\n".join(f"{x:.2f},{y:.2f}" for x, y in zip(wl, y2, strict=True))
        + "\n",
        encoding="utf-8",
    )

    # 1. SDK compare()
    batch = compare([led1, led2], normalize="max", find_peaks=True, colorimetry=True)
    rows = batch.rows()
    assert len(rows) == 2
    assert rows[0]["cct_k"] is not None and rows[1]["cct_k"] is not None
    assert rows[0]["cct_k"] > rows[1]["cct_k"]  # Cool LED > Warm LED CCT

    md = batch.to_markdown()
    assert "Lumio Batch Comparison Report" in md
    assert "CRI Ra / R9" in md
    assert r"\toprule" in batch.to_latex()
    assert "file_name,reader" in batch.to_csv()
    svg_overlay = batch.to_svg()
    assert ET.fromstring(svg_overlay).tag.endswith("svg")

    # 2. CLI lumio compare
    out_svg = tmp_path / "overlay.svg"
    res = runner.invoke(
        app,
        [
            "compare",
            str(led1),
            str(led2),
            "--normalize",
            "max",
            "--peaks",
            "--cie",
            "-o",
            str(out_svg),
        ],
    )
    assert res.exit_code == 0
    assert out_svg.exists() and "<svg" in out_svg.read_text(encoding="utf-8")

    # 3. WebUI /api/compare + /api/analyze CIE SVG
    pytest.importorskip("fastapi.testclient")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from lumio.webui import create_app

    client = TestClient(create_app(samples_dir=SAMPLES_DIR))
    r_single = client.post(
        "/api/analyze",
        data={"sample_name": "led_ocean.txt", "normalize": "max", "colorimetry": "true"},
    )
    assert r_single.status_code == 200
    body = r_single.json()
    assert "<svg" in body["exports"]["cie_svg"]
    assert body["summary"]["colorimetry"]["cri_ra"] is not None
    assert "Wavelength" in body["exports"]["csv"]

    r_cmp = client.post(
        "/api/compare",
        files=[
            ("files", ("led_cool.txt", led1.read_bytes(), "text/plain")),
            ("files", ("led_warm.csv", led2.read_bytes(), "text/csv")),
        ],
        data={"normalize": "max", "find_peaks": "true", "colorimetry": "true"},
    )
    assert r_cmp.status_code == 200
    cmp_body = r_cmp.json()
    assert len(cmp_body["rows"]) == 2
    assert len(cmp_body["series"]) == 2
    assert "<svg" in cmp_body["exports"]["svg"]
