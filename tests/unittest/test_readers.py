"""Tests for instrument readers, conservative format sniffing, and malformed-file handling."""

from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest

from lumio.errors import LumioFileNotFoundError, MalformedFileError, UnsupportedFormatError
from lumio.readers import (
    DelimitedReader,
    JcampReader,
    OceanOpticsReader,
    ReadOptions,
    SpcReader,
    list_readers,
    read_spectrum,
    resolve_reader,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"


def _build_spc_bytes(
    *,
    y_values: list[float],
    ffirst: float = 400.0,
    flast: float = 700.0,
    fxtype: int = 3,  # nm
    fytype: int = 2,  # absorbance
    fexp: int = -128,  # IEEE float32
    ftflgs: int = 0,
    fnsub: int = 1,
    x_values: list[float] | None = None,
) -> bytes:
    header = bytearray(512)
    npts = len(y_values)
    struct.pack_into("<BBBb", header, 0, ftflgs, 0x4B, 0, fexp)
    struct.pack_into("<IddI", header, 4, npts, ffirst, flast, fnsub)
    struct.pack_into("<BBBB", header, 28, fxtype, fytype, 0, 0)
    # Packed date: 2026-05-14 10:30
    fdate = (2026 << 20) | (5 << 16) | (14 << 11) | (10 << 6) | 30
    struct.pack_into("<I", header, 32, fdate)
    header[45:54] = b"LumioSPC\x00"

    buf = bytearray(header)
    if (ftflgs & 0x80) and x_values is not None:
        buf.extend(struct.pack(f"<{npts}f", *x_values))

    subheader = bytearray(32)
    struct.pack_into("<BbHfffII", subheader, 0, 0, fexp, 0, 0.0, 0.0, 0.0, npts, 4)
    buf.extend(subheader)

    if fexp == -128:
        buf.extend(struct.pack(f"<{npts}f", *y_values))
    elif ftflgs & 0x01:
        scale = 2.0 ** (fexp - 16)
        ints = [int(round(v / scale)) for v in y_values]
        buf.extend(struct.pack(f"<{npts}h", *ints))
    else:
        scale = 2.0 ** (fexp - 32)
        ints = [int(round(v / scale)) for v in y_values]
        buf.extend(struct.pack(f"<{npts}i", *ints))
    return bytes(buf)


def test_list_readers_static_registry() -> None:
    infos = list_readers()
    ids = [r.id for r in infos]
    assert ids == [
        "bruker_opus",
        "renishaw_wdf",
        "thermo_spa",
        "spc",
        "jcamp",
        "agilent_cary",
        "ocean_optics",
        "beam_image",
        "delimited",
    ]
    # Generic delimited must have lowest priority
    assert infos[-1].priority < infos[0].priority


def test_ocean_optics_reader_sniff_and_read() -> None:
    sample = SAMPLES_DIR / "led_ocean.txt"
    reader, conf = resolve_reader(sample)
    assert reader.id == "ocean_optics"
    assert conf >= 0.8

    ir = read_spectrum(sample)
    assert ir.source.reader == "ocean_optics"
    assert ir.raw.x_axis.unit == "nm"
    assert ir.raw.y_axis.unit == "counts"
    assert ir.raw.point_count == 201
    assert ir.instrument.integration_time_ms == pytest.approx(15.0)
    assert ir.instrument.averages == 10
    assert ir.instrument.boxcar_width == 2
    assert ir.provenance[0].stage == "read"
    assert ir.provenance[0].algorithm == "ocean_optics"


def test_jcamp_reader_sniff_and_read() -> None:
    sample = SAMPLES_DIR / "raman_polystyrene.jdx"
    reader, conf = resolve_reader(sample)
    assert reader.id == "jcamp"
    assert conf >= 0.9

    ir = read_spectrum(sample)
    assert ir.source.reader == "jcamp"
    assert ir.raw.x_axis.unit == "cm-1"
    assert ir.raw.point_count > 100
    assert ir.instrument.excitation_wavelength_nm == pytest.approx(785.0)
    # Verify non-hijack by generic delimited reader
    assert DelimitedReader().sniff(sample, sample.read_bytes()[:4096]) == 0.0


def test_jcamp_xypoints_and_descending_ftir(tmp_path: Path) -> None:
    p = tmp_path / "ftir.dx"
    p.write_text(
        "##TITLE=Descending FTIR Test\n"
        "##JCAMP-DX=5.01\n"
        "##DATA TYPE=INFRARED SPECTRUM\n"
        "##XUNITS=1/CM\n"
        "##YUNITS=ABSORBANCE\n"
        "##XFACTOR=1.0\n"
        "##YFACTOR=0.01\n"
        "##XYPOINTS=(XY..XY)\n"
        "4000, 10; 3000, 50; 2000, 20; 1000, 80\n"
        "##END=\n",
        encoding="utf-8",
    )
    ir = JcampReader().read(p)
    assert ir.raw.x == (4000.0, 3000.0, 2000.0, 1000.0)
    assert ir.raw.y == pytest.approx((0.1, 0.5, 0.2, 0.8))
    assert ir.raw.is_monotonic_decreasing
    assert ir.raw.x_axis.unit == "cm-1"
    assert ir.raw.y_axis.unit == "absorbance"


def test_spc_reader_float_int16_txvals_and_multisubfile(tmp_path: Path) -> None:
    # 1. Standard built-in sample
    sample = SAMPLES_DIR / "ftir_sample.spc"
    reader, conf = resolve_reader(sample)
    assert reader.id == "spc"
    assert conf >= 0.9
    ir_sample = read_spectrum(sample)
    assert ir_sample.raw.x_axis.unit == "cm-1"
    assert ir_sample.raw.y_axis.unit == "absorbance"
    assert ir_sample.raw.point_count >= 100

    # 2. Custom X array (TXVALS) + int16 scaling (TSPREC) + multi-subfile warning
    p = tmp_path / "custom.spc"
    xs = [400.0, 450.0, 520.0, 610.0, 700.0]
    ys = [0.125, 0.5, 1.25, 0.75, 0.25]
    p.write_bytes(
        _build_spc_bytes(
            y_values=ys,
            x_values=xs,
            ftflgs=0x80 | 0x01,  # TXVALS | TSPREC
            fexp=4,
            fnsub=3,
        )
    )
    ir = SpcReader().read(p)
    assert ir.raw.x == pytest.approx(tuple(xs), rel=1e-5)
    assert ir.raw.y == pytest.approx(tuple(ys), rel=1e-3)
    assert ir.instrument.averages == 4
    assert ir.instrument.acquired_at == "2026-05-14T10:30:00"
    assert any(w.code == "multi_subfile_first_only" for w in ir.warnings)


def test_delimited_reader_missing_units_warning_and_override(tmp_path: Path) -> None:
    p = tmp_path / "unitless.csv"
    p.write_text("col_a,col_b\n400,10\n450,50\n500,20\n", encoding="utf-8")

    ir = read_spectrum(p)
    assert ir.source.reader == "delimited"
    assert ir.raw.x_axis.unit == "unknown"
    assert ir.raw.y_axis.unit == "unknown"
    warning_codes = {w.code for w in ir.warnings}
    assert "missing_x_unit" in warning_codes
    assert "missing_y_unit" in warning_codes

    # Explicit user override suppresses unknown unit
    ir_override = read_spectrum(p, options=ReadOptions(x_unit="nm", y_unit="counts"))
    assert ir_override.raw.x_axis.unit == "nm"
    assert ir_override.raw.y_axis.unit == "counts"
    assert not any(w.code == "missing_x_unit" for w in ir_override.warnings)


def test_malformed_and_unsupported_files_raise_typed_errors(tmp_path: Path) -> None:
    # Missing file
    with pytest.raises(LumioFileNotFoundError):
        read_spectrum(tmp_path / "does_not_exist.txt")

    # Unsupported non-spectral JSON file
    json_file = tmp_path / "not_a_spectrum.json"
    json_file.write_text('{"hello": "world"}', encoding="utf-8")
    with pytest.raises(UnsupportedFormatError):
        read_spectrum(json_file)

    # Unknown explicit reader ID
    with pytest.raises(UnsupportedFormatError):
        read_spectrum(SAMPLES_DIR / "led_ocean.txt", reader="nonexistent_vendor")

    # Malformed Ocean Optics (missing data rows)
    bad_ocean = tmp_path / "bad_ocean.txt"
    bad_ocean.write_text(
        "SpectraSuite Data File\n>>>>>Begin Spectral Data<<<<<\nnot_a_number\n", encoding="utf-8"
    )
    with pytest.raises(MalformedFileError):
        OceanOpticsReader().read(bad_ocean)

    # Malformed JCAMP-DX (truncated / missing data block)
    bad_jdx = tmp_path / "bad.jdx"
    bad_jdx.write_text("##TITLE=Broken\n##JCAMP-DX=5.01\n##END=\n", encoding="utf-8")
    with pytest.raises(MalformedFileError):
        JcampReader().read(bad_jdx)

    # Truncated binary SPC
    bad_spc = tmp_path / "truncated.spc"
    bad_spc.write_bytes(b"\x00\x4b" + b"\x00" * 100)
    with pytest.raises(MalformedFileError):
        SpcReader().read(bad_spc)

    # Malformed delimited file (corrupt row mid-stream)
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("Wavelength (nm),Counts\n400,10\n450,corrupt\n500,20\n", encoding="utf-8")
    with pytest.raises(MalformedFileError):
        DelimitedReader().read(bad_csv)

    # Fixture sanity check: ensure malformed fixture file fails cleanly
    trunc_fixture = FIXTURES_DIR / "malformed_truncated.spc"
    if trunc_fixture.exists():
        with pytest.raises(MalformedFileError):
            SpcReader().read(trunc_fixture)
        assert math.isfinite(1.0)
