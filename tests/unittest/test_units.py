"""Tests for exact CODATA spectral unit conversions and optical Y-axis transforms."""

from __future__ import annotations

import math

import numpy as np
import pytest

from lumio.errors import UnitConversionError
from lumio.processing.units import (
    HC_EV_NM,
    convert_x_axis,
    convert_x_values,
    convert_y_axis,
)
from lumio.schema import (
    AxisSpec,
    InstrumentMetadata,
    OpticsIR,
    SignalSeries,
    SourceInfo,
    normalize_x_unit,
    normalize_y_unit,
)


def _make_ir(
    x: list[float],
    y: list[float],
    *,
    x_unit: str = "nm",
    x_label: str = "Wavelength",
    y_unit: str = "transmittance_pct",
    y_label: str = "Transmittance",
    excitation_nm: float | None = None,
) -> OpticsIR:
    return OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(file_name="u.csv", reader="delimited", sha256="b" * 64, bytes=128),
        instrument=InstrumentMetadata(excitation_wavelength_nm=excitation_nm),
        raw=SignalSeries(
            x_axis=AxisSpec(label=x_label, unit=x_unit),
            y_axis=AxisSpec(label=y_label, unit=y_unit),
            x=tuple(x),
            y=tuple(y),
        ),
    )


def test_unit_string_normalization_conservative() -> None:
    assert normalize_x_unit("Wavelength (nm)") == "nm"
    assert normalize_x_unit("1/CM") == "cm-1"
    assert normalize_x_unit("Raman Shift (cm^-1)") == "cm-1"
    assert normalize_x_unit("Photon Energy [eV]") == "eV"
    assert normalize_x_unit("Frequency (THz)") == "THz"
    assert normalize_x_unit("Microns (µm)") == "um"
    assert normalize_x_unit("Column 1") == "unknown"
    assert normalize_x_unit(None) == "unknown"

    assert normalize_y_unit("%T") == "transmittance_pct"
    assert normalize_y_unit("Transmittance") == "transmittance_frac"
    assert normalize_y_unit("Absorbance (OD)") == "absorbance"
    assert normalize_y_unit("Counts") == "counts"
    assert normalize_y_unit("Mystery Signal") == "unknown"


def test_codata_x_unit_roundtrips() -> None:
    nm = np.array([400.0, 500.0, 632.8, 1000.0])

    ev = convert_x_values(nm, "nm", "eV")
    assert ev[1] == pytest.approx(HC_EV_NM / 500.0, rel=1e-13)
    assert np.allclose(convert_x_values(ev, "eV", "nm"), nm, rtol=1e-13)

    cm_inv = convert_x_values(nm, "nm", "cm-1")
    assert cm_inv[1] == pytest.approx(20000.0, rel=1e-13)
    assert np.allclose(convert_x_values(cm_inv, "cm-1", "nm"), nm, rtol=1e-13)

    thz = convert_x_values(nm, "nm", "THz")
    assert thz[3] == pytest.approx(299.792458, rel=1e-12)
    assert np.allclose(convert_x_values(thz, "THz", "nm"), nm, rtol=1e-13)

    um = convert_x_values(nm, "nm", "um")
    assert um[3] == pytest.approx(1.0, rel=1e-15)
    assert np.allclose(convert_x_values(um, "um", "nm"), nm, rtol=1e-15)


def test_convert_x_axis_resorts_monotonically_with_aligned_y() -> None:
    ir = _make_ir([400.0, 500.0, 800.0], [10.0, 20.0, 30.0], x_unit="nm")
    ev_ir = convert_x_axis(ir, "eV")

    assert ev_ir.processed is not None
    assert ev_ir.processed.x_axis.unit == "eV"
    assert ev_ir.processed.is_monotonic_increasing
    # 800 nm -> lowest eV (1.5498 eV) carries y=30.0; 400 nm -> highest eV carries y=10.0
    assert ev_ir.processed.y == (30.0, 20.0, 10.0)
    # Raw remains unchanged
    assert ir.raw.x == (400.0, 500.0, 800.0)


def test_raman_shift_requires_excitation_wavelength() -> None:
    ir_no_exc = _make_ir(
        [500.0, 1000.0, 1600.0], [1.0, 5.0, 2.0], x_unit="cm-1", x_label="Raman Shift"
    )
    with pytest.raises(UnitConversionError):
        convert_x_axis(ir_no_exc, "nm")

    ir_exc = _make_ir(
        [0.0, 1000.0],
        [1.0, 5.0],
        x_unit="cm-1",
        x_label="Raman Shift",
        excitation_nm=532.0,
    )
    nm_ir = convert_x_axis(ir_exc, "nm")
    assert nm_ir.processed is not None
    assert nm_ir.processed.x[0] == pytest.approx(532.0, rel=1e-12)
    expected_stokes_nm = 1e7 / (1e7 / 532.0 - 1000.0)
    assert nm_ir.processed.x[1] == pytest.approx(expected_stokes_nm, rel=1e-12)


def test_unit_conversion_rejects_unknown_and_non_positive() -> None:
    ir_unknown = _make_ir([400.0, 500.0], [1.0, 2.0], x_unit="unknown")
    with pytest.raises(UnitConversionError):
        convert_x_axis(ir_unknown, "eV")

    with pytest.raises(UnitConversionError):
        convert_x_values(np.array([0.0, 500.0]), "nm", "eV")

    with pytest.raises(UnitConversionError):
        convert_x_values(np.array([-10.0, 500.0]), "nm", "cm-1")


def test_y_axis_optical_conversions() -> None:
    ir = _make_ir([500.0, 600.0], [10.0, 100.0], y_unit="transmittance_pct")
    abs_ir = convert_y_axis(ir, "absorbance")
    assert abs_ir.processed is not None
    assert abs_ir.processed.y_axis.unit == "absorbance"
    assert abs_ir.processed.y[0] == pytest.approx(1.0, rel=1e-12)
    assert abs_ir.processed.y[1] == pytest.approx(0.0, abs=1e-12)

    back_ir = convert_y_axis(abs_ir, "transmittance_pct")
    assert back_ir.processed is not None
    assert math.isclose(back_ir.processed.y[0], 10.0, rel_tol=1e-12)
    assert math.isclose(back_ir.processed.y[1], 100.0, rel_tol=1e-12)

    ir_counts = _make_ir([500.0, 600.0], [100.0, 200.0], y_unit="counts")
    with pytest.raises(UnitConversionError):
        convert_y_axis(ir_counts, "absorbance")
