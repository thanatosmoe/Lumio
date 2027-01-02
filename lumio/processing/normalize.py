"""Deterministic spectral intensity normalization operators."""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..errors import InsufficientSignalError
from ..schema import AxisSpec, OpticsIR, ProvenanceStep, SignalSeries
from ._utils import require_1d_signal, trapezoid_integral

NormalizeMethod = Literal["none", "max", "minmax", "area", "zscore"]


def apply_normalize(
    ir: OpticsIR,
    *,
    method: NormalizeMethod = "max",
) -> OpticsIR:
    """Normalize the active 1D spectral intensity without mutating ``ir.raw``.

    Supported methods:
    - ``"max"``: divide by ``max(abs(y))`` so peak amplitude equals 1.0.
    - ``"minmax"``: affine map ``[y_min, y_max]`` onto ``[0.0, 1.0]``.
    - ``"area"``: divide by integrated trapezoidal area ``integral(|y(x)| dx)``.
    - ``"zscore"``: subtract mean and divide by standard deviation.
    """
    if method == "none":
        return ir.model_copy(deep=True)

    sig = require_1d_signal(ir, operation="Spectral normalization")
    x_arr = np.asarray(sig.x, dtype=np.float64)
    y_arr = np.asarray(sig.y, dtype=np.float64)

    if method == "max":
        scale = float(np.max(np.abs(y_arr)))
        if scale <= 1e-18:
            raise InsufficientSignalError("Cannot peak-normalize an identically zero spectrum.")
        y_norm = y_arr / scale
    elif method == "minmax":
        y_min = float(np.min(y_arr))
        span = float(np.max(y_arr) - y_min)
        if span <= 1e-18:
            raise InsufficientSignalError("Cannot min-max normalize a flat spectrum (zero span).")
        y_norm = (y_arr - y_min) / span
    elif method == "area":
        order = np.argsort(x_arr, kind="mergesort")
        area = trapezoid_integral(np.abs(y_arr[order]), x_arr[order])
        if area <= 1e-18:
            raise InsufficientSignalError(
                "Cannot area-normalize a spectrum with zero integrated area."
            )
        y_norm = y_arr / area
    elif method == "zscore":
        std = float(np.std(y_arr))
        if std <= 1e-18:
            raise InsufficientSignalError("Cannot z-score normalize a constant spectrum.")
        y_norm = (y_arr - float(np.mean(y_arr))) / std
    else:  # pragma: no cover
        raise ValueError(f"Unsupported normalization method: {method!r}")

    new_y_axis = AxisSpec(
        label=f"Normalized {sig.y_axis.label}",
        unit="intensity_au",
        original_label=sig.y_axis.original_label,
    )
    updated = ir.model_copy(deep=True)
    updated.processed = SignalSeries(
        x_axis=sig.x_axis,
        y_axis=new_y_axis,
        x=sig.x,
        y=tuple(float(v) for v in y_norm),
    )
    updated.baseline = None
    updated.provenance.append(
        ProvenanceStep(
            stage="normalize",
            algorithm=method,
            params={"method": method},
        )
    )
    return updated


__all__ = [
    "NormalizeMethod",
    "apply_normalize",
]
