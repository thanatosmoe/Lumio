"""Regression tests covering code review P0/P1/P2 fixes across readers, physics, render, and surfaces."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from lumio import compare, parse
from lumio.cli.main import app as cli_app
from lumio.errors import AnalysisNotApplicableError, LumioError, MalformedFileError
from lumio.mcp.server import tool_analyze_spectrum
from lumio.processing import (
    apply_baseline_als,
    apply_normalize,
    apply_smooth_savgol,
    compute_colorimetry,
    compute_tauc_bandgap,
    compute_tmm_spectrum,
    convert_x_axis,
    convert_y_axis,
    crop_x_range,
    deconvolve_peaks,
    detect_and_fit_peaks,
    fit_thin_film_thickness,
)
from lumio.readers import (
    AgilentCaryReader,
    BrukerOpusReader,
    JcampReader,
    RenishawWdfReader,
    SpcReader,
)
from lumio.render import escape_latex, render_svg
from lumio.schema import AxisSpec, OpticsIR, SignalSeries, SourceInfo
from lumio.webui.app import create_app

_SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples"
_runner = CliRunner()


def _opus_param_block(entries: list[tuple[str, int, bytes]]) -> bytes:
    buf = bytearray()
    for tag, ptype, payload in entries:
        buf.extend(tag.encode("latin-1")[:3].ljust(4, b"\x00"))
        pad_len = len(payload) + (len(payload) % 2)
        buf.extend(struct.pack("<HH", ptype, pad_len // 2))
        buf.extend(payload.ljust(pad_len, b"\x00"))
        if len(buf) % 4 != 0:
            buf.extend(b"\x00" * (4 - (len(buf) % 4)))
    buf.extend(b"END\x00" + struct.pack("<HH", 0, 0))
    return bytes(buf)


def _write_opus(path: Path, data_bytes: bytes, dstat_bytes: bytes) -> None:
    if len(data_bytes) % 4 != 0:
        data_bytes += b"\x00" * (4 - (len(data_bytes) % 4))
    if len(dstat_bytes) % 4 != 0:
        dstat_bytes += b"\x00" * (4 - (len(dstat_bytes) % 4))
    dir_off = 24
    data_off = dir_off + 2 * 12
    dstat_off = data_off + len(data_bytes)
    header = b"\x0a\x0a\xfe\xfe" + struct.pack("<dIII", 920622.0, dir_off, 10, 2)
    directory = struct.pack("<III", 0x040F, len(data_bytes) // 4, data_off) + struct.pack(
        "<III", 0x0407, len(dstat_bytes) // 4, dstat_off
    )
    path.write_bytes(header + directory + data_bytes + dstat_bytes)


def test_jcamp_sqz_e_only_line_and_affn_scientific_notation(tmp_path: Path) -> None:
    sqz_file = tmp_path / "sqz_e.jdx"
    sqz_file.write_text(
        "##TITLE=SQZ E-Only Test\n"
        "##JCAMP-DX=4.24\n"
        "##XUNITS=1/CM\n"
        "##YUNITS=ABSORBANCE\n"
        "##XFACTOR=1.0\n"
        "##YFACTOR=1.0\n"
        "##FIRSTX=400.0\n"
        "##LASTX=402.0\n"
        "##NPOINTS=3\n"
        "##XYDATA=(X++(Y..Y))\n"
        "400.0 E00 E12 e34\n"
        "##END=\n",
        encoding="utf-8",
    )
    ir_sqz = JcampReader().read(sqz_file)
    assert ir_sqz.raw is not None
    assert ir_sqz.raw.y == pytest.approx((500.0, 512.0, -534.0))

    sci_file = tmp_path / "affn_sci.jdx"
    sci_file.write_text(
        "##TITLE=AFFN Scientific\n"
        "##JCAMP-DX=4.24\n"
        "##XUNITS=NANOMETERS\n"
        "##YUNITS=ABSORBANCE\n"
        "##XFACTOR=1.0\n"
        "##YFACTOR=1.0\n"
        "##FIRSTX=400.0\n"
        "##LASTX=402.0\n"
        "##NPOINTS=3\n"
        "##XYDATA=(X++(Y..Y))\n"
        "400.0 1.25e-3 2.50E+2 3e-1\n"
        "##END=\n",
        encoding="utf-8",
    )
    ir_sci = JcampReader().read(sci_file)
    assert ir_sci.raw is not None
    assert ir_sci.raw.y == pytest.approx((1.25e-3, 250.0, 0.3))


def test_bruker_opus_unknown_dxu_and_malformed_params(tmp_path: Path) -> None:
    data = struct.pack("<4f", 1.0, 2.0, 3.0, 4.0)

    # Unknown DXU must NOT silently default to cm-1
    opus_unknown = tmp_path / "unknown_dxu.opus"
    dstat_unknown = _opus_param_block(
        [
            ("NPT", 0, struct.pack("<i", 4)),
            ("FXV", 1, struct.pack("<d", 1.0)),
            ("LXV", 1, struct.pack("<d", 4.0)),
            ("DXU", 2, b"SEC\x00"),
        ]
    )
    _write_opus(opus_unknown, data, dstat_unknown)
    ir = BrukerOpusReader().read(opus_unknown)
    assert ir.raw is not None
    assert ir.raw.x_axis.unit == "unknown"
    assert any(w.code == "missing_x_unit" for w in ir.warnings)

    # Non-numeric FXV raises MalformedFileError rather than raw ValueError
    opus_bad_fxv = tmp_path / "bad_fxv.opus"
    dstat_bad_fxv = _opus_param_block(
        [
            ("NPT", 0, struct.pack("<i", 4)),
            ("FXV", 2, b"NOT_A_NUM\x00"),
            ("LXV", 1, struct.pack("<d", 4.0)),
        ]
    )
    _write_opus(opus_bad_fxv, data, dstat_bad_fxv)
    with pytest.raises(MalformedFileError):
        BrukerOpusReader().read(opus_bad_fxv)

    # NPT exceeding data block length raises MalformedFileError even when file has trailing blocks
    opus_npt_overrun = tmp_path / "npt_overrun.opus"
    dstat_overrun = _opus_param_block(
        [
            ("NPT", 0, struct.pack("<i", 10)),
            ("FXV", 1, struct.pack("<d", 400.0)),
            ("LXV", 1, struct.pack("<d", 800.0)),
        ]
    )
    _write_opus(opus_npt_overrun, data, dstat_overrun)
    with pytest.raises(MalformedFileError):
        BrukerOpusReader().read(opus_npt_overrun)


def test_renishaw_wdf_omitted_ylst_marks_unknown_y_unit(tmp_path: Path) -> None:
    hdr = bytearray(512)
    struct.pack_into("<4sIQ", hdr, 0, b"WDF1", 1, 512)
    struct.pack_into("<I", hdr, 60, 4)
    struct.pack_into("<QQ", hdr, 64, 1, 1)
    data_payload = struct.pack("<4f", 10.0, 20.0, 30.0, 40.0)
    data_blk = struct.pack("<4sIQ", b"DATA", 0, 16 + len(data_payload)) + data_payload
    xlst_payload = struct.pack("<II4f", 1, 1, 100.0, 200.0, 300.0, 400.0)
    xlst_blk = struct.pack("<4sIQ", b"XLST", 0, 16 + len(xlst_payload)) + xlst_payload

    wdf_path = tmp_path / "no_ylst.wdf"
    wdf_path.write_bytes(bytes(hdr) + data_blk + xlst_blk)
    ir = RenishawWdfReader().read(wdf_path)
    assert ir.raw is not None
    assert ir.raw.y_axis.unit == "unknown"
    assert any(w.code == "missing_y_unit" for w in ir.warnings)


def test_spc_legacy_exponent_overflow_raises_malformed(tmp_path: Path) -> None:
    buf = bytearray(256 + 16)
    buf[0] = 0
    buf[1] = 0x4D
    struct.pack_into("<h", buf, 2, 2000)
    struct.pack_into("<fff", buf, 4, 4.0, 400.0, 403.0)
    spc_path = tmp_path / "old_overflow.spc"
    spc_path.write_bytes(bytes(buf))
    with pytest.raises(MalformedFileError):
        SpcReader().read(spc_path)


def test_agilent_cary_rejects_nul_bytes_and_handles_leading_blank_lines(tmp_path: Path) -> None:
    bad_cary = tmp_path / "binary_cary.csv"
    bad_cary.write_bytes(b"Sample,\x00\nWavelength (nm),Abs\n400,0.1\n401,0.2\n")
    with pytest.raises(MalformedFileError):
        AgilentCaryReader().read(bad_cary)

    padded_cary = tmp_path / "padded_cary.csv"
    padded_cary.write_text(
        "\n\nMySample,\nWavelength (nm),Abs\n400.0,0.5\n450.0,0.2\n500.0,0.1\n",
        encoding="utf-8",
    )
    ir = AgilentCaryReader().read(padded_cary)
    assert ir.raw is not None
    assert ir.raw.point_count == 3
    assert ir.raw.x == pytest.approx((400.0, 450.0, 500.0))


def test_1d_processing_stages_reject_beam_image_with_typed_error() -> None:
    ir_beam = parse(_SAMPLES_DIR / "laser_beam_spot.png").ir
    for fn in (
        lambda ir: convert_x_axis(ir, "eV"),
        lambda ir: convert_y_axis(ir, "absorbance"),
        lambda ir: crop_x_range(ir, 10.0, 20.0),
        lambda ir: apply_baseline_als(ir),
        lambda ir: apply_smooth_savgol(ir),
        lambda ir: apply_normalize(ir, method="max"),
        lambda ir: detect_and_fit_peaks(ir),
        lambda ir: deconvolve_peaks(ir),
        lambda ir: compute_colorimetry(ir),
        lambda ir: compute_tauc_bandgap(ir),
    ):
        with pytest.raises(AnalysisNotApplicableError):
            fn(ir_beam)


def test_thin_film_cauchy_bounds_and_pipeline_trigger(tmp_path: Path) -> None:
    wl = np.linspace(400.0, 850.0, 181)
    r_true, _ = compute_tmm_spectrum(wl, [(2.05, 350.0)], n_substrate=1.52)
    ir = OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(file_name="film.csv", reader="delimited", sha256="a" * 64, bytes=128),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm"),
            y_axis=AxisSpec(label="Reflectance", unit="reflectance_frac"),
            x=tuple(float(v) for v in wl),
            y=tuple(float(v) for v in r_true),
        ),
    )
    # Initial guess outside default Cauchy bounds must not crash with raw ValueError
    fitted = fit_thin_film_thickness(
        ir, cauchy=(1.02, 0.30, 0.0), fit_cauchy=True, thickness_bounds_nm=(100.0, 600.0)
    )
    assert fitted.thin_film is not None
    assert fitted.thin_film.dispersion_model == "cauchy"

    # Pipeline triggers fit_thin_film_thickness when only thin_film_fit_cauchy=True is passed
    csv_path = tmp_path / "film_refl.csv"
    lines = ["Wavelength (nm),Reflectance"] + [
        f"{x:.2f},{y:.6f}" for x, y in zip(wl, r_true, strict=True)
    ]
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = parse(csv_path, thin_film_fit_cauchy=True, thin_film_bounds_nm=(100.0, 600.0))
    assert res.thin_film is not None
    assert abs(res.thin_film.thickness_nm - 350.0) < 15.0


def test_latex_escaping_no_double_escape_and_batch_table(tmp_path: Path) -> None:
    escaped = escape_latex(r"a\b_c%d&e#f$g^h~i{j}")
    assert r"\textbackslash{}" in escaped
    assert r"\textbackslash\{\}" not in escaped
    assert r"\_" in escaped and r"\%" in escaped and r"\&" in escaped and r"\#" in escaped

    f1 = tmp_path / "sample_50%&1.csv"
    f2 = tmp_path / "sample_#2$a.csv"
    content = "Wavelength (nm),Intensity (counts)\n450,10\n500,50\n550,20\n"
    f1.write_text(content, encoding="utf-8")
    f2.write_text(content, encoding="utf-8")
    tex = compare([f1, f2]).to_latex()
    assert r"sample\_50\%\&1.csv" in tex
    assert r"sample\_\#2\$a.csv" in tex


def test_svg_and_webui_suppress_raw_overlay_after_normalization() -> None:
    res_norm = parse(_SAMPLES_DIR / "led_ocean.txt", normalize="max")
    svg_norm = render_svg(res_norm.ir)
    assert ">Raw<" not in svg_norm

    res_als = parse(_SAMPLES_DIR / "led_ocean.txt", baseline="als")
    svg_als = render_svg(res_als.ir)
    assert ">Raw<" in svg_als

    client = TestClient(create_app(samples_dir=_SAMPLES_DIR))
    resp = client.post("/api/analyze", data={"sample_name": "led_ocean.txt", "normalize": "max"})
    assert resp.status_code == 200
    assert resp.json()["plot"]["raw_x"] == []


def test_cli_webui_mcp_structured_error_handling() -> None:
    led = _SAMPLES_DIR / "led_ocean.txt"
    beam = _SAMPLES_DIR / "laser_beam_spot.png"

    # CLI invalid parameters exit cleanly with code 1 (no uncaught traceback)
    for extra_args in (
        ["--deconv-centers", "1350,bad"],
        ["--x-min", "420"],
        ["--smooth", "savgol", "--smooth-window", "4"],
    ):
        res = _runner.invoke(cli_app, ["parse", str(led), *extra_args])
        assert res.exit_code == 1
        assert "Error [" in res.output

    # WebUI returns structured HTTP 422 JSON rather than HTTP 500
    client = TestClient(create_app(samples_dir=_SAMPLES_DIR))
    for form_data in (
        {"sample_name": "led_ocean.txt", "baseline": "invalid"},
        {"sample_name": "led_ocean.txt", "x_min": "420"},
        {"sample_name": "laser_beam_spot.png", "baseline": "als"},
    ):
        r = client.post("/api/analyze", data=form_data)
        assert r.status_code == 422
        assert "error" in r.json()

    # Comparing two 2D beam PNGs returns HTTP 422 rather than HTTP 500
    beam_bytes = beam.read_bytes()
    r_cmp = client.post(
        "/api/compare",
        files=[
            ("files", ("beam1.png", beam_bytes, "image/png")),
            ("files", ("beam2.png", beam_bytes, "image/png")),
        ],
    )
    assert r_cmp.status_code == 422
    assert "error" in r_cmp.json()

    # MCP returns structured error dicts instead of raising uncaught exceptions
    for kwargs in (
        {"baseline": "invalid"},
        {"x_min": 420.0},
    ):
        out = tool_analyze_spectrum(str(led), **kwargs)
        assert "error" in out and out["error"]["code"] == "invalid_parameter"

    out_beam = tool_analyze_spectrum(str(beam), baseline="als")
    assert "error" in out_beam and out_beam["error"]["code"] == "analysis_not_applicable"

    # ParseResult.save_csv on beam image raises typed LumioError
    with pytest.raises(LumioError):
        parse(beam).save_csv(Path("unused.csv"))
