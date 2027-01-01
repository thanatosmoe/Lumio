"""Tests for Renishaw WiRE (.wdf) and Thermo OMNIC (.spa) binary readers."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest

from lumio.errors import MalformedFileError
from lumio.readers import RenishawWdfReader, ThermoSpaReader, read_spectrum, resolve_reader


def _build_wdf_bytes(
    *,
    x: np.ndarray,
    y: np.ndarray,
    laser_nm: float = 532.0,
    nspectra: int = 1,
    title: str = "Si 520 cm-1 Reference",
) -> bytes:
    npts = int(x.size)
    hdr = bytearray(512)
    struct.pack_into("<4sIQ", hdr, 0, b"WDF1", 1, 512)
    struct.pack_into("<I", hdr, 60, npts)
    struct.pack_into("<QQ", hdr, 64, nspectra, nspectra)
    struct.pack_into("<I", hdr, 80, 5)
    struct.pack_into("<f", hdr, 128, float(1e7 / laser_nm))
    title_b = title.encode("utf-8")[:150]
    hdr[240 : 240 + len(title_b)] = title_b

    # DATA block
    y_payload = struct.pack(f"<{npts}f", *[float(v) for v in y])
    data_blk = struct.pack("<4sIQ", b"DATA", 0, 16 + len(y_payload)) + y_payload

    # XLST block (data_type=1 Spectral, data_unit=1 Raman Shift cm-1)
    x_payload = struct.pack("<II", 1, 1) + struct.pack(f"<{npts}f", *[float(v) for v in x])
    xlst_blk = struct.pack("<4sIQ", b"XLST", 0, 16 + len(x_payload)) + x_payload

    # YLST block (data_type=1, data_unit=3 Counts)
    ylst_blk = struct.pack("<4sIQ", b"YLST", 0, 24) + struct.pack("<II", 1, 3)

    return bytes(hdr) + data_blk + xlst_blk + ylst_blk


def _build_spa_bytes(
    *,
    y: np.ndarray,
    first_x: float = 4000.0,
    last_x: float = 400.0,
    title: str = "OMNIC FTIR Polymer",
    nscans: int = 32,
) -> bytes:
    npts = int(y.size)
    buf = bytearray(304 + 2 * 16)
    buf[0:18] = b"Spectral Data File"
    t_bytes = title.encode("latin-1")[:200]
    buf[30 : 30 + len(t_bytes)] = t_bytes
    struct.pack_into("<H", buf, 296, 2)  # 2 sections

    sec_hdr_off = len(buf)
    sec_hdr = bytearray(32)
    struct.pack_into("<I", sec_hdr, 4, npts)
    struct.pack_into("<BB", sec_hdr, 8, 1, 1)  # cm-1, absorbance
    struct.pack_into("<ff", sec_hdr, 16, first_x, last_x)
    struct.pack_into("<I", sec_hdr, 24, nscans)

    sec_data_off = sec_hdr_off + len(sec_hdr)
    sec_data = struct.pack(f"<{npts}f", *[float(v) for v in y])

    # Section directory entries at 304
    struct.pack_into("<HII", buf, 304, 2, sec_hdr_off, len(sec_hdr))
    struct.pack_into("<HII", buf, 320, 3, sec_data_off, len(sec_data))

    return bytes(buf) + bytes(sec_hdr) + sec_data


def test_renishaw_wdf_sniff_read_and_malformed(tmp_path: Path) -> None:
    x = np.linspace(200.0, 1200.0, 101)
    y = 50.0 + 1200.0 * np.exp(-0.5 * ((x - 520.5) / 5.0) ** 2)
    wdf_path = tmp_path / "silicon.wdf"
    wdf_path.write_bytes(_build_wdf_bytes(x=x, y=y, laser_nm=532.0, nspectra=2))

    reader, conf = resolve_reader(wdf_path)
    assert reader.id == "renishaw_wdf"
    assert conf >= 0.95

    ir = read_spectrum(wdf_path)
    assert ir.source.reader == "renishaw_wdf"
    assert ir.raw is not None
    assert ir.raw.point_count == 101
    assert ir.raw.x_axis.unit == "cm-1"
    assert ir.raw.y_axis.unit == "counts"
    assert ir.instrument.vendor == "Renishaw"
    assert ir.instrument.excitation_wavelength_nm == pytest.approx(532.0, rel=1e-4)
    assert ir.instrument.averages == 5
    assert any(w.code == "multi_spectrum_first_only" for w in ir.warnings)

    # Truncated WDF fails cleanly
    bad_wdf = tmp_path / "truncated.wdf"
    bad_wdf.write_bytes(b"WDF1" + b"\x00" * 100)
    with pytest.raises(MalformedFileError):
        RenishawWdfReader().read(bad_wdf)


def test_thermo_spa_sniff_read_and_malformed(tmp_path: Path) -> None:
    y = 0.05 + 0.8 * np.exp(-0.5 * ((np.linspace(4000.0, 400.0, 121) - 1720.0) / 40.0) ** 2)
    spa_path = tmp_path / "polymer.spa"
    spa_path.write_bytes(_build_spa_bytes(y=y, first_x=4000.0, last_x=400.0, nscans=32))

    reader, conf = resolve_reader(spa_path)
    assert reader.id == "thermo_spa"
    assert conf >= 0.95

    ir = read_spectrum(spa_path)
    assert ir.source.reader == "thermo_spa"
    assert ir.raw is not None
    assert ir.raw.point_count == 121
    assert ir.raw.x_axis.unit == "cm-1"
    assert ir.raw.y_axis.unit == "absorbance"
    assert ir.raw.x[0] == pytest.approx(4000.0)
    assert ir.raw.x[-1] == pytest.approx(400.0)
    assert ir.instrument.vendor == "Thermo Fisher Scientific"
    assert ir.instrument.averages == 32

    # Truncated SPA fails cleanly
    bad_spa = tmp_path / "truncated.spa"
    bad_spa.write_bytes(b"Spectral Data File" + b"\x00" * 100)
    with pytest.raises(MalformedFileError):
        ThermoSpaReader().read(bad_spa)
