"""Internal shared helpers for deterministic 1D signal processing."""

from __future__ import annotations

import numpy as np

from ..errors import AnalysisNotApplicableError
from ..schema import OpticsIR, SignalSeries

# NumPy 2.0 added np.trapezoid and deprecated np.trapz; support both NumPy 1.26 and 2.x cleanly.
_TRAPZ_FN = getattr(np, "trapezoid", None) or np.trapz  # type: ignore[attr-defined]


def trapezoid_integral(y: np.ndarray, x: np.ndarray) -> float:
    """Compute trapezoidal integral of ``y`` with respect to ``x`` across NumPy 1.26+ and 2.x."""
    return float(_TRAPZ_FN(y, x))


def require_1d_signal(ir: OpticsIR, *, operation: str) -> SignalSeries:
    """Return ``ir.active_signal`` for 1D spectral modalities or raise AnalysisNotApplicableError."""
    if ir.modality == "beam_image_2d" or (ir.raw is None and ir.processed is None):
        raise AnalysisNotApplicableError(
            f"{operation} requires a 1D spectral measurement (got modality={ir.modality!r}).",
            hint="Use --beam / fit_beam_gaussian_2d for 2D laser beam profile images.",
        )
    return ir.active_signal


__all__ = [
    "require_1d_signal",
    "trapezoid_integral",
]
