"""Exact CODATA spectral axis unit conversions and optical intensity transforms."""

from __future__ import annotations

import numpy as np

from ..errors import InsufficientSignalError, UnitConversionError
from ..schema import (
    AxisSpec,
    OpticsIR,
    ProvenanceStep,
    SignalSeries,
    SpectralXUnit,
    SpectralYUnit,
    normalize_x_unit,
    normalize_y_unit,
)
from ._utils import require_1d_signal

# Exact SI / CODATA 2018-2022 defining physical constants
PLANCK_H_J_S: float = 6.62607015e-34
SPEED_OF_LIGHT_M_S: float = 299_792_458.0
ELEMENTARY_CHARGE_C: float = 1.602176634e-19

# Derived exact conversion factors
HC_EV_NM: float = (
    PLANCK_H_J_S * SPEED_OF_LIGHT_M_S / ELEMENTARY_CHARGE_C
) * 1e9  # 1239.8419843320026
C_THZ_NM: float = SPEED_OF_LIGHT_M_S * 1e-3  # 299792.458 THz * nm
CM_INV_PER_NM: float = 1e7  # 10^7 nm / cm

_X_AXIS_LABELS: dict[str, str] = {
    "nm": "Wavelength",
    "um": "Wavelength",
    "cm-1": "Wavenumber",
    "eV": "Photon Energy",
    "THz": "Frequency",
}

_Y_AXIS_LABELS: dict[str, str] = {
    "transmittance_pct": "Transmittance",
    "transmittance_frac": "Transmittance",
    "reflectance_pct": "Reflectance",
    "reflectance_frac": "Reflectance",
    "absorbance": "Absorbance",
}


def convert_x_values(
    x: np.ndarray,
    from_unit: str,
    to_unit: str,
    *,
    is_raman_shift: bool = False,
    excitation_wavelength_nm: float | None = None,
) -> np.ndarray:
    """Convert a 1D numpy array between canonical spectral X units using exact CODATA constants.

    Supported canonical units: ``"nm"``, ``"um"``, ``"cm-1"``, ``"eV"``, ``"THz"``.
    Raises ``UnitConversionError`` if either unit is ``"unknown"``/unsupported or values are <= 0.
    """
    src = normalize_x_unit(from_unit)
    dst = normalize_x_unit(to_unit)

    if src == "unknown":
        raise UnitConversionError(
            f"Cannot convert from unknown X-axis unit ({from_unit!r}).",
            hint="Pass --x-unit <nm|um|cm-1|eV|THz> to declare the source physical unit.",
        )
    if dst == "unknown":
        raise UnitConversionError(
            f"Unsupported target X-axis unit: {to_unit!r}.",
            hint="Supported target X units are: nm, um, cm-1, eV, THz.",
        )

    arr = np.asarray(x, dtype=np.float64)
    if not np.all(np.isfinite(arr)):
        raise UnitConversionError("X-axis contains non-finite values.")

    if src == dst:
        return arr.copy()

    # Step 1: Convert source unit to absolute wavelength in nm
    if src == "nm":
        _require_positive(arr, "nm")
        nm = arr
    elif src == "um":
        _require_positive(arr, "um")
        nm = arr * 1000.0
    elif src == "eV":
        _require_positive(arr, "eV")
        nm = HC_EV_NM / arr
    elif src == "THz":
        _require_positive(arr, "THz")
        nm = C_THZ_NM / arr
    elif src == "cm-1":
        if is_raman_shift:
            if excitation_wavelength_nm is None or excitation_wavelength_nm <= 0:
                raise UnitConversionError(
                    "Converting Raman shift (cm-1) to another spectral unit requires excitation_wavelength_nm.",
                    hint="Provide --excitation-nm <wavelength_nm> (e.g. 532 or 785).",
                )
            abs_cm_inv = (CM_INV_PER_NM / excitation_wavelength_nm) - arr
            if np.any(abs_cm_inv <= 0):
                raise UnitConversionError(
                    "Raman shift exceeds excitation wavenumber, yielding non-positive absolute wavenumber."
                )
            nm = CM_INV_PER_NM / abs_cm_inv
        else:
            _require_positive(arr, "cm-1")
            nm = CM_INV_PER_NM / arr
    else:  # pragma: no cover - defensive guard
        raise UnitConversionError(f"Unsupported source unit: {src}")

    # Step 2: Convert absolute wavelength (nm) to target unit
    if dst == "nm":
        return nm
    if dst == "um":
        return nm / 1000.0
    if dst == "cm-1":
        return CM_INV_PER_NM / nm
    if dst == "eV":
        return HC_EV_NM / nm
    if dst == "THz":
        return C_THZ_NM / nm
    raise UnitConversionError(f"Unsupported target unit: {dst}")  # pragma: no cover


def convert_x_axis(ir: OpticsIR, target_unit: SpectralXUnit | str) -> OpticsIR:
    """Return a new ``OpticsIR`` with its processed X-axis converted to ``target_unit``.

    Re-sorts the converted spectrum into monotonically ascending X order while keeping
    ``y`` (and ``baseline`` if present) aligned. Never mutates ``ir.raw``.
    """
    sig = require_1d_signal(ir, operation="X-axis unit conversion")
    dst = normalize_x_unit(str(target_unit))
    if dst == "unknown":
        raise UnitConversionError(
            f"Unsupported target X-axis unit: {target_unit!r}.",
            hint="Supported X units are: nm, um, cm-1, eV, THz.",
        )

    is_raman = "raman" in sig.x_axis.label.lower()
    x_arr = np.asarray(sig.x, dtype=np.float64)
    y_arr = np.asarray(sig.y, dtype=np.float64)

    new_x = convert_x_values(
        x_arr,
        sig.x_axis.unit,
        dst,
        is_raman_shift=is_raman,
        excitation_wavelength_nm=ir.instrument.excitation_wavelength_nm,
    )

    # Sort ascending to preserve canonical monotonic increasing order after reciprocal transforms
    order = np.argsort(new_x, kind="mergesort")
    sorted_x = new_x[order]
    sorted_y = y_arr[order]

    new_baseline: tuple[float, ...] | None = None
    if ir.baseline is not None:
        base_arr = np.asarray(ir.baseline, dtype=np.float64)[order]
        new_baseline = tuple(float(v) for v in base_arr)

    new_x_axis = AxisSpec(
        label=_X_AXIS_LABELS.get(dst, sig.x_axis.label),
        unit=dst,
        original_label=sig.x_axis.original_label,
    )
    new_processed = SignalSeries(
        x_axis=new_x_axis,
        y_axis=sig.y_axis,
        x=tuple(float(v) for v in sorted_x),
        y=tuple(float(v) for v in sorted_y),
    )

    updated = ir.model_copy(deep=True)
    updated.processed = new_processed
    updated.baseline = new_baseline
    updated.provenance.append(
        ProvenanceStep(
            stage="unit_convert",
            algorithm="codata_x_convert",
            params={"from_unit": sig.x_axis.unit, "to_unit": dst},
        )
    )
    return updated


def convert_y_axis(ir: OpticsIR, target_unit: SpectralYUnit | str) -> OpticsIR:
    """Return a new ``OpticsIR`` with its processed Y-axis converted between compatible optical units.

    Supports lossless conversions among:
    - ``transmittance_pct`` <-> ``transmittance_frac`` <-> ``absorbance``
    - ``reflectance_pct`` <-> ``reflectance_frac``
    """
    sig = require_1d_signal(ir, operation="Y-axis unit conversion")
    src = normalize_y_unit(sig.y_axis.unit)
    dst = normalize_y_unit(str(target_unit))

    if src == "unknown":
        raise UnitConversionError(
            "Cannot convert from unknown Y-axis unit.",
            hint="Pass --y-unit to declare the source Y unit explicitly.",
        )
    if dst == "unknown":
        raise UnitConversionError(
            f"Unsupported target Y-axis unit: {target_unit!r}.",
            hint="Supported Y conversion targets: absorbance, transmittance_frac, transmittance_pct, reflectance_frac, reflectance_pct.",
        )

    y_arr = np.asarray(sig.y, dtype=np.float64)
    if src == dst:
        new_y = y_arr.copy()
    elif src in ("transmittance_pct", "transmittance_frac", "absorbance") and dst in (
        "transmittance_pct",
        "transmittance_frac",
        "absorbance",
    ):
        # First convert to transmittance_frac
        if src == "transmittance_pct":
            t_frac = y_arr / 100.0
        elif src == "transmittance_frac":
            t_frac = y_arr
        else:  # absorbance
            t_frac = np.power(10.0, -y_arr)

        if dst == "transmittance_frac":
            new_y = t_frac
        elif dst == "transmittance_pct":
            new_y = t_frac * 100.0
        else:  # absorbance
            if np.any(t_frac <= 0.0):
                raise UnitConversionError(
                    "Cannot convert non-positive transmittance values to absorbance (-log10(T)).",
                    hint="Inspect dark-corrected spectrum or remove non-positive transmittance points.",
                )
            new_y = -np.log10(t_frac)
    elif src == "reflectance_pct" and dst == "reflectance_frac":
        new_y = y_arr / 100.0
    elif src == "reflectance_frac" and dst == "reflectance_pct":
        new_y = y_arr * 100.0
    else:
        raise UnitConversionError(
            f"Incompatible Y-axis conversion from {src!r} to {dst!r}.",
            hint="Only physically equivalent transmittance/absorbance or reflectance units can be converted.",
        )

    new_y_axis = AxisSpec(
        label=_Y_AXIS_LABELS.get(dst, sig.y_axis.label),
        unit=dst,
        original_label=sig.y_axis.original_label,
    )
    if not np.all(np.isfinite(new_y)):
        raise UnitConversionError(
            f"Y-axis conversion from {src!r} to {dst!r} produced non-finite values.",
            hint="Inspect extreme input values before converting optical units.",
        )
    new_processed = SignalSeries(
        x_axis=sig.x_axis,
        y_axis=new_y_axis,
        x=sig.x,
        y=tuple(float(v) for v in new_y),
    )

    updated = ir.model_copy(deep=True)
    updated.processed = new_processed
    updated.baseline = None
    updated.provenance.append(
        ProvenanceStep(
            stage="unit_convert",
            algorithm="optical_y_convert",
            params={"from_unit": src, "to_unit": dst},
        )
    )
    return updated


def crop_x_range(ir: OpticsIR, x_min: float, x_max: float) -> OpticsIR:
    """Crop the active 1D signal to ``[min(x_min, x_max), max(x_min, x_max)]`` ROI.

    Never mutates ``ir.raw``; writes the cropped trace into ``ir.processed`` and keeps
    ``baseline`` aligned if present.
    """
    sig = require_1d_signal(ir, operation="ROI X-range cropping")
    lo, hi = (float(x_min), float(x_max)) if x_min <= x_max else (float(x_max), float(x_min))
    if lo == hi:
        raise InsufficientSignalError(
            f"ROI x_range [{lo}, {hi}] has zero width.",
            hint="Pass distinct --x-min and --x-max values.",
        )

    x_arr = np.asarray(sig.x, dtype=np.float64)
    y_arr = np.asarray(sig.y, dtype=np.float64)
    mask = (x_arr >= lo) & (x_arr <= hi)
    count = int(np.sum(mask))
    if count < 3:
        raise InsufficientSignalError(
            f"ROI [{lo:.4g}, {hi:.4g}] {sig.x_axis.unit} contains only {count} points (need >= 3).",
            hint=f"Active signal spans [{sig.x_min:.4g}, {sig.x_max:.4g}] {sig.x_axis.unit}.",
        )

    new_processed = SignalSeries(
        x_axis=sig.x_axis,
        y_axis=sig.y_axis,
        x=tuple(float(v) for v in x_arr[mask]),
        y=tuple(float(v) for v in y_arr[mask]),
    )
    new_baseline: tuple[float, ...] | None = None
    if ir.baseline is not None:
        base_arr = np.asarray(ir.baseline, dtype=np.float64)[mask]
        new_baseline = tuple(float(v) for v in base_arr)

    updated = ir.model_copy(deep=True)
    updated.processed = new_processed
    updated.baseline = new_baseline
    updated.provenance.append(
        ProvenanceStep(
            stage="crop",
            algorithm="x_range_roi",
            params={"x_min": lo, "x_max": hi, "points": count, "unit": sig.x_axis.unit},
        )
    )
    return updated


def _require_positive(arr: np.ndarray, unit: str) -> None:
    if np.any(arr <= 0.0):
        raise UnitConversionError(
            f"Non-positive value encountered in X-axis ({unit}); physical spectral coordinate must be > 0.",
            hint="Filter out non-positive X values before performing reciprocal unit conversions.",
        )


__all__ = [
    "CM_INV_PER_NM",
    "C_THZ_NM",
    "ELEMENTARY_CHARGE_C",
    "HC_EV_NM",
    "PLANCK_H_J_S",
    "SPEED_OF_LIGHT_M_S",
    "convert_x_axis",
    "convert_x_values",
    "convert_y_axis",
    "crop_x_range",
]
