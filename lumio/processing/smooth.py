"""Deterministic spectral smoothing filters (Savitzky-Golay and Gaussian)."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import savgol_filter

from ..errors import InsufficientSignalError
from ..schema import OpticsIR, ProvenanceStep, SignalSeries
from ._utils import require_1d_signal


def apply_smooth_savgol(
    ir: OpticsIR,
    *,
    window_length: int = 11,
    polyorder: int = 3,
) -> OpticsIR:
    """Apply a Savitzky-Golay smoothing filter to the active signal.

    Args:
        ir: Input ``OpticsIR`` (never mutated in place).
        window_length: Odd window size >= 3.
        polyorder: Polynomial order strictly smaller than ``window_length``.
    """
    sig = require_1d_signal(ir, operation="Spectral smoothing")
    n = sig.point_count
    if window_length < 3 or window_length % 2 == 0:
        raise ValueError(f"window_length must be an odd integer >= 3 (got {window_length}).")
    if polyorder < 0 or polyorder >= window_length:
        raise ValueError(
            f"polyorder must satisfy 0 <= polyorder < window_length (got {polyorder}, window={window_length})."
        )
    if n < window_length:
        raise InsufficientSignalError(
            f"Savitzky-Golay smoothing with window_length={window_length} requires at least {window_length} points (got {n}).",
            hint="Reduce window_length or disable smoothing for short spectra.",
        )

    y_arr = np.asarray(sig.y, dtype=np.float64)
    smoothed = np.asarray(
        savgol_filter(y_arr, window_length=window_length, polyorder=polyorder),
        dtype=np.float64,
    )

    updated = ir.model_copy(deep=True)
    updated.processed = SignalSeries(
        x_axis=sig.x_axis,
        y_axis=sig.y_axis,
        x=sig.x,
        y=tuple(float(v) for v in smoothed),
    )
    updated.provenance.append(
        ProvenanceStep(
            stage="smooth",
            algorithm="savgol",
            params={"window_length": window_length, "polyorder": polyorder},
        )
    )
    return updated


def apply_smooth_gaussian(
    ir: OpticsIR,
    *,
    sigma: float = 2.0,
) -> OpticsIR:
    """Apply a 1D Gaussian convolution smoothing filter (in sample-index units)."""
    sig = require_1d_signal(ir, operation="Spectral smoothing")
    if sigma <= 0.0:
        raise ValueError(f"sigma must be > 0 (got {sigma}).")
    if sig.point_count < 3:
        raise InsufficientSignalError(
            f"Gaussian smoothing requires at least 3 points (got {sig.point_count})."
        )

    y_arr = np.asarray(sig.y, dtype=np.float64)
    smoothed = np.asarray(gaussian_filter1d(y_arr, sigma=sigma), dtype=np.float64)

    updated = ir.model_copy(deep=True)
    updated.processed = SignalSeries(
        x_axis=sig.x_axis,
        y_axis=sig.y_axis,
        x=sig.x,
        y=tuple(float(v) for v in smoothed),
    )
    updated.provenance.append(
        ProvenanceStep(
            stage="smooth",
            algorithm="gaussian",
            params={"sigma": sigma},
        )
    )
    return updated


__all__ = [
    "apply_smooth_gaussian",
    "apply_smooth_savgol",
]
