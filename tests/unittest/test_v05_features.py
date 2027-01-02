"""Analytical ground-truth, reader, ROI, and HTML report tests for Lumio v0.5.0."""

from __future__ import annotations

import math
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from lumio import OpticsIR, parse
from lumio.cli.main import app as cli_app
from lumio.errors import InsufficientSignalError, MalformedFileError
from lumio.processing import (
    cauchy_index,
    compute_colorimetry,
    compute_tmm_spectrum,
    deconvolve_peaks,
    fit_thin_film_thickness,
    resolve_material_index,
)
from lumio.readers import read_spectrum, resolve_reader
from lumio.render import render_html_report, render_svg
from lumio.schema import AxisSpec, SignalSeries, SourceInfo
from lumio.webui.app import create_app

_SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples"
_runner = CliRunner()


def _make_1d_ir(
    x: np.ndarray,
    y: np.ndarray,
    *,
    x_unit: str = "cm-1",
    x_label: str = "Raman Shift",
    y_unit: str = "counts",
    y_label: str = "Intensity",
    name: str = "synthetic.txt",
) -> OpticsIR:
    return OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(file_name=name, reader="synthetic", sha256="0" * 64, bytes=128),
        raw=SignalSeries(
            x_axis=AxisSpec(label=x_label, unit=x_unit),
            y_axis=AxisSpec(label=y_label, unit=y_unit),
            x=tuple(float(v) for v in x),
            y=tuple(float(v) for v in y),
        ),
    )


def _build_opus_param_block(entries: list[tuple[str, int, bytes]]) -> bytes:
    out = bytearray()
    for tag, ptype, payload in entries:
        tag_b = tag.encode("latin-1")[:3].ljust(4, b"\x00")
        pad_len = len(payload) + (len(payload) % 2)
        padded = payload.ljust(pad_len, b"\x00")
        n_words = pad_len // 2
        out.extend(tag_b)
        out.extend(struct.pack("<HH", ptype, n_words))
        out.extend(padded)
        if len(out) % 4 != 0:
            out.extend(b"\x00" * (4 - (len(out) % 4)))
    out.extend(b"END\x00" + struct.pack("<HH", 0, 0))
    return bytes(out)


def _build_synthetic_opus_file(path: Path) -> tuple[np.ndarray, np.ndarray]:
    npt = 64
    fxv, lxv = 4000.0, 400.0
    x = np.linspace(fxv, lxv, npt, dtype=np.float64)
    y = (0.05 + 0.8 * np.exp(-0.5 * ((x - 1720.0) / 45.0) ** 2)).astype(np.float32)

    dstat = _build_opus_param_block(
        [
            ("NPT", 0, struct.pack("<i", npt)),
            ("FXV", 1, struct.pack("<d", fxv)),
            ("LXV", 1, struct.pack("<d", lxv)),
            ("CSF", 1, struct.pack("<d", 1.0)),
            ("DXU", 2, b"WN\x00\x00"),
            ("DAT", 2, b"02/01/2027\x00\x00"),
        ]
    )
    inst_block = _build_opus_param_block(
        [
            ("INS", 2, b"VERTEX 70v\x00\x00"),
            ("SNM", 2, b"Polymer_Film_A\x00\x00"),
            ("NSS", 0, struct.pack("<i", 32)),
            ("RES", 1, struct.pack("<d", 4.0)),
        ]
    )
    data_bytes = y.tobytes()

    # Header (24 bytes) + 3 directory entries (36 bytes) = 60 bytes
    dir_off = 24
    blocks_spec = [
        (0x040F, data_bytes),  # AB data
        (0x0407, dstat),  # AB dstat
        (32, inst_block),  # Instrument metadata
    ]
    cur_ptr = dir_off + len(blocks_spec) * 12
    dir_buf = bytearray()
    payload_buf = bytearray()
    for btype, bbytes in blocks_spec:
        if len(bbytes) % 4 != 0:
            bbytes = bbytes + b"\x00" * (4 - (len(bbytes) % 4))
        dir_buf.extend(struct.pack("<III", btype, len(bbytes) // 4, cur_ptr))
        payload_buf.extend(bbytes)
        cur_ptr += len(bbytes)

    header = b"\x0a\x0a\xfe\xfe" + struct.pack("<dIII", 920622.0, dir_off, 10, len(blocks_spec))
    path.write_bytes(header + bytes(dir_buf) + bytes(payload_buf))
    return x, y.astype(np.float64)


def test_global_deconvolution_overlapping_gaussian_doublet() -> None:
    """Overlapping doublet separated by 0.8 * FWHM recovers centers <0.15 and area fractions <2%."""
    x = np.linspace(1200.0, 1550.0, 351)
    fwhm = 50.0
    sigma = fwhm / (2.0 * math.sqrt(2.0 * math.log(2.0)))
    # Separation = 40.0 = 0.8 * FWHM (heavily overlapping shoulder!)
    c1, c2 = 1350.0, 1390.0
    a1, a2 = 200.0, 100.0  # True area fractions: 2/3 (0.6667) and 1/3 (0.3333)
    y = (
        12.0
        + a1 * np.exp(-0.5 * ((x - c1) / sigma) ** 2)
        + a2 * np.exp(-0.5 * ((x - c2) / sigma) ** 2)
    )

    ir = _make_1d_ir(x, y)
    res = deconvolve_peaks(ir, model="gaussian", centers=[1348.0, 1392.0])

    assert res.raw == ir.raw  # Raw immutability invariant
    assert res.deconvolution is not None
    assert res.deconvolution.component_count == 2
    assert res.deconvolution.r_squared > 0.9999
    assert len(res.peaks) == 2

    p1, p2 = res.peaks
    assert abs(p1.center - c1) < 0.15
    assert abs(p2.center - c2) < 0.15
    assert p1.area_fraction is not None and p2.area_fraction is not None
    assert abs(p1.area_fraction - (2.0 / 3.0)) < 0.02
    assert abs(p2.area_fraction - (1.0 / 3.0)) < 0.02
    assert abs((p1.area_fraction + p2.area_fraction) - 1.0) < 1e-6

    # SVG renderer draws sub-peak components and composite fit cleanly as valid XML
    svg = render_svg(res)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "Deconv Fit" in svg
    assert "Sub-peaks (2)" in svg


def test_global_deconvolution_auto_shoulder_and_lorentzian() -> None:
    """Automatic shoulder seeding with n_peaks=2 resolves Lorentzian overlapping doublet."""
    x = np.linspace(900.0, 1150.0, 251)
    g1, g2 = 15.0, 15.0
    y = (
        5.0
        + 180.0 * (g1**2) / ((x - 1000.0) ** 2 + g1**2)
        + 90.0 * (g2**2) / ((x - 1032.0) ** 2 + g2**2)
    )
    ir = _make_1d_ir(x, y)

    res = deconvolve_peaks(ir, model="lorentzian", n_peaks=2)
    assert res.deconvolution is not None
    assert res.deconvolution.r_squared > 0.999
    assert len(res.peaks) == 2
    assert abs(res.peaks[0].center - 1000.0) < 0.5
    assert abs(res.peaks[1].center - 1032.0) < 0.5


def test_dispersive_tmm_material_preset_and_cauchy_fit() -> None:
    """Dispersive Sellmeier/Cauchy TMM recovers film thickness within <1%."""
    wl = np.linspace(400.0, 850.0, 226)
    n_sio2, disp, _ = resolve_material_index("SiO2", np.array([587.6]))
    assert disp == "sellmeier"
    assert abs(float(n_sio2[0]) - 1.4585) < 0.0008

    # Synthetic 320 nm TiO2 film on BK7 substrate
    n_tio2, _, _ = resolve_material_index("TiO2", wl)
    n_bk7, _, _ = resolve_material_index("BK7", wl)
    r_true, t_true = compute_tmm_spectrum(wl, [(n_tio2, 320.0)], n_substrate=n_bk7)
    assert np.allclose(r_true + t_true, 1.0, atol=1e-6)

    ir = _make_1d_ir(
        wl,
        r_true,
        x_unit="nm",
        x_label="Wavelength",
        y_unit="reflectance_frac",
        y_label="Reflectance",
    )
    fitted = fit_thin_film_thickness(
        ir, material="TiO2", n_substrate="BK7", thickness_bounds_nm=(100.0, 600.0)
    )
    assert fitted.thin_film is not None
    assert fitted.thin_film.dispersion_model == "cauchy"
    assert fitted.thin_film.material_preset == "TiO2"
    assert abs(fitted.thin_film.thickness_nm - 320.0) / 320.0 < 0.01
    assert fitted.thin_film.r_squared > 0.9999

    # Joint Cauchy (d, A, B) refinement from approximate constant n starting point
    n_custom = cauchy_index(wl, 2.05, 0.025, 0.0)
    r_c, _ = compute_tmm_spectrum(wl, [(n_custom, 410.0)], n_substrate=1.52)
    ir_c = _make_1d_ir(
        wl, r_c, x_unit="nm", x_label="Wavelength", y_unit="reflectance_frac", y_label="Reflectance"
    )
    fitted_c = fit_thin_film_thickness(
        ir_c, n_film=2.10, fit_cauchy=True, thickness_bounds_nm=(150.0, 700.0)
    )
    assert fitted_c.thin_film is not None
    assert fitted_c.thin_film.dispersion_model == "cauchy"
    assert abs(fitted_c.thin_film.thickness_nm - 410.0) / 410.0 < 0.01
    assert fitted_c.thin_film.r_squared > 0.999


def test_photometry_ler_and_excitation_purity() -> None:
    """555 nm narrow green yields LER ~683 lm/W & purity >0.95; equal-energy white has purity ~0."""
    wl = np.linspace(380.0, 780.0, 401)
    green = np.exp(-0.5 * ((wl - 555.0) / 1.5) ** 2)
    ir_g = compute_colorimetry(
        _make_1d_ir(wl, green, x_unit="nm", x_label="Wavelength", y_unit="irradiance")
    )
    assert ir_g.colorimetry is not None
    assert ir_g.colorimetry.ler_lm_per_w is not None
    assert abs(ir_g.colorimetry.ler_lm_per_w - 683.0) < 2.0
    assert ir_g.colorimetry.excitation_purity is not None
    assert ir_g.colorimetry.excitation_purity > 0.95

    white = np.ones_like(wl)
    ir_w = compute_colorimetry(
        _make_1d_ir(wl, white, x_unit="nm", x_label="Wavelength", y_unit="irradiance")
    )
    assert ir_w.colorimetry is not None
    assert ir_w.colorimetry.excitation_purity is not None
    assert ir_w.colorimetry.excitation_purity < 0.02
    assert ir_w.colorimetry.ler_lm_per_w is not None
    assert 170.0 < ir_w.colorimetry.ler_lm_per_w < 210.0


def test_bruker_opus_reader_and_malformed_guard(tmp_path: Path) -> None:
    opus_path = tmp_path / "polymer.0"
    x_exp, y_exp = _build_synthetic_opus_file(opus_path)

    reader, conf = resolve_reader(opus_path)
    assert reader.id == "bruker_opus"
    assert conf >= 0.95

    ir = read_spectrum(opus_path)
    assert ir.source.reader == "bruker_opus"
    assert ir.instrument.vendor == "Bruker"
    assert ir.instrument.model == "VERTEX 70v"
    assert ir.instrument.averages == 32
    assert ir.raw is not None
    assert ir.raw.x_axis.unit == "cm-1"
    assert ir.raw.y_axis.unit == "absorbance"
    assert np.allclose(ir.raw.x, x_exp, atol=1e-4)
    assert np.allclose(ir.raw.y, y_exp, atol=1e-5)

    bad = tmp_path / "corrupt.opus"
    bad.write_bytes(b"\x0a\x0a\xfe\xfe" + b"\x00" * 24)
    with pytest.raises(MalformedFileError):
        read_spectrum(bad, reader="bruker_opus")


def test_agilent_cary_reader_and_no_csv_hijack(tmp_path: Path) -> None:
    cary_path = tmp_path / "cds_cary.csv"
    cary_path.write_text(
        "CdS_Sample,,Reference,,\n"
        "Wavelength (nm),Abs,Wavelength (nm),Abs,\n"
        "400.0,0.812,400.0,0.001,\n"
        "450.0,0.510,450.0,0.001,\n"
        "500.0,0.120,500.0,0.001,\n"
        "550.0,0.004,550.0,0.001,\n"
        "\n"
        "Instrument:,Cary 5000\n"
        "Collection Time:,2027-01-02 10:15:00\n"
        "Scan Rate (nm/min):,600.0\n",
        encoding="utf-8",
    )

    reader, conf = resolve_reader(cary_path)
    assert reader.id == "agilent_cary"
    assert conf >= 0.90

    ir = read_spectrum(cary_path)
    assert ir.source.reader == "agilent_cary"
    assert ir.instrument.vendor == "Agilent / Varian"
    assert ir.instrument.model == "Cary 5000"
    assert ir.instrument.extra.get("sample_name") == "CdS_Sample"
    assert ir.raw is not None
    assert ir.raw.x_axis.unit == "nm"
    assert ir.raw.y_axis.unit == "absorbance"
    assert ir.raw.point_count == 4
    assert any(w.code == "multi_channel_cary" for w in ir.warnings)

    # Plain 1-header UV-Vis CSV must still resolve to delimited (no hijacking!)
    plain_reader, _ = resolve_reader(_SAMPLES_DIR / "uvvis_bandgap.csv")
    assert plain_reader.id == "delimited"


def test_roi_crop_html_report_cli_and_webui(tmp_path: Path) -> None:
    led_sample = _SAMPLES_DIR / "led_ocean.txt"
    result = parse(
        led_sample,
        x_range=(420.0, 660.0),
        baseline="als",
        deconvolve=True,
        deconv_model="gaussian",
        colorimetry=True,
    )
    assert result.raw is not None and result.processed is not None
    assert result.raw.point_count == 201  # Immutable raw untouched!
    assert result.processed.point_count < 201
    assert result.processed.x_min >= 420.0
    assert result.processed.x_max <= 660.0
    assert result.deconvolution is not None
    assert result.colorimetry is not None and result.colorimetry.ler_lm_per_w is not None

    # Empty ROI raises InsufficientSignalError cleanly
    with pytest.raises(InsufficientSignalError):
        parse(led_sample, x_range=(900.0, 950.0))

    # Self-contained offline HTML report (zero external CDN links)
    html_str = render_html_report(result.ir)
    assert "<!DOCTYPE html>" in html_str
    assert "<svg" in html_str
    assert (
        "<script src=" not in html_str and "<link " not in html_str and "https://" not in html_str
    )
    assert "LaTeX Booktabs Table" in html_str

    out_html = tmp_path / "led_report.html"
    cli_res = _runner.invoke(
        cli_app,
        [
            "parse",
            str(led_sample),
            "--x-min",
            "410",
            "--x-max",
            "680",
            "--baseline",
            "als",
            "--deconvolve",
            "--cie",
            "-o",
            str(out_html),
        ],
    )
    assert cli_res.exit_code == 0, cli_res.output
    assert out_html.exists() and out_html.stat().st_size > 2000

    # WebUI /api/analyze supports ROI, deconvolution, and HTML export
    client = TestClient(create_app(samples_dir=_SAMPLES_DIR))
    resp = client.post(
        "/api/analyze",
        data={
            "sample_name": "led_ocean.txt",
            "x_min": "410",
            "x_max": "680",
            "baseline": "als",
            "deconvolve": "true",
            "deconv_model": "gaussian",
            "colorimetry": "true",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"]["deconvolution"] is not None
    assert body["summary"]["colorimetry"]["ler_lm_per_w"] is not None
    assert "<!DOCTYPE html>" in body["exports"]["html"]
