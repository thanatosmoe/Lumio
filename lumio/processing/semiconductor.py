"""Deterministic Tauc plot optical bandgap estimation for semiconductors and thin films."""

from __future__ import annotations

import math
from typing import Literal

import numpy as np

from ..errors import AnalysisNotApplicableError, InsufficientSignalError
from ..schema import BandgapMetrics, OpticsIR, ProvenanceStep
from ._utils import require_1d_signal
from .units import convert_x_values

TaucTransition = Literal["direct_allowed", "indirect_allowed"]


def compute_tauc_bandgap(
    ir: OpticsIR,
    *,
    transition: TaucTransition = "direct_allowed",
    thickness_cm: float | None = None,
    fit_window_ev: tuple[float, float] | None = None,
) -> OpticsIR:
    """Estimate optical bandgap $E_g$ (eV) via Tauc plot linear absorption-edge extrapolation.

    Uses $(\\alpha h\\nu)^n$ vs $h\\nu$ with $n = 2$ for ``direct_allowed`` and
    $n = 1/2$ for ``indirect_allowed``. Accepts ``absorbance``, ``transmittance_pct``,
    or ``transmittance_frac`` spectra with an X-axis convertible to ``eV``.
    """
    sig = require_1d_signal(ir, operation="Tauc bandgap estimation")
    if sig.x_axis.unit == "unknown":
        raise AnalysisNotApplicableError(
            "Tauc bandgap estimation requires a known X-axis unit convertible to eV.",
            hint="Pass --x-unit nm (or eV / um / cm-1).",
        )

    y_unit = sig.y_axis.unit
    if y_unit not in ("absorbance", "transmittance_pct", "transmittance_frac"):
        raise AnalysisNotApplicableError(
            f"Tauc bandgap requires absorbance or transmittance data (got y_unit={y_unit!r}).",
            hint="Provide a UV-Vis absorbance/transmittance spectrum or pass --y-unit.",
        )

    if thickness_cm is not None and thickness_cm <= 0.0:
        raise ValueError("thickness_cm must be > 0 when provided.")

    x_arr = np.asarray(sig.x, dtype=np.float64)
    y_arr = np.asarray(sig.y, dtype=np.float64)

    energy_ev = (
        x_arr.copy()
        if sig.x_axis.unit == "eV"
        else convert_x_values(
            x_arr,
            sig.x_axis.unit,
            "eV",
            is_raman_shift="raman" in sig.x_axis.label.lower(),
            excitation_wavelength_nm=ir.instrument.excitation_wavelength_nm,
        )
    )

    order = np.argsort(energy_ev, kind="mergesort")
    e_sorted = energy_ev[order]
    y_sorted = y_arr[order]

    if e_sorted.size < 10:
        raise InsufficientSignalError(
            f"Tauc bandgap estimation requires at least 10 spectral points (got {e_sorted.size})."
        )

    # Convert to absorbance proxy A >= 0
    if y_unit == "absorbance":
        absorbance = np.clip(y_sorted, 0.0, None)
    elif y_unit == "transmittance_pct":
        t_frac = y_sorted / 100.0
        if np.all(t_frac <= 0.0):
            raise InsufficientSignalError("Transmittance spectrum has no positive values.")
        absorbance = -np.log10(np.clip(t_frac, 1e-12, 1.0))
    else:
        if np.all(y_sorted <= 0.0):
            raise InsufficientSignalError("Transmittance spectrum has no positive values.")
        absorbance = -np.log10(np.clip(y_sorted, 1e-12, 1.0))

    alpha = (2.302585092994046 * absorbance / thickness_cm) if thickness_cm else absorbance
    exponent = 2.0 if transition == "direct_allowed" else 0.5
    tauc_y = np.power(np.clip(alpha * e_sorted, 0.0, None), exponent)

    t_max = float(np.max(tauc_y))
    if t_max <= 0.0:
        raise InsufficientSignalError(
            "Tauc ordinate is identically zero; no absorption edge found."
        )

    if fit_window_ev is not None:
        lo_e, hi_e = float(fit_window_ev[0]), float(fit_window_ev[1])
        if lo_e >= hi_e:
            raise ValueError("fit_window_ev must satisfy low < high.")
        mask = (e_sorted >= lo_e) & (e_sorted <= hi_e)
        if int(np.sum(mask)) < 4:
            raise InsufficientSignalError(
                f"Specified fit_window_ev=({lo_e}, {hi_e}) contains fewer than 4 points."
            )
        slope, intercept, r2 = _linear_fit(e_sorted[mask], tauc_y[mask])
        if slope <= 0.0:
            raise InsufficientSignalError(
                "Tauc fit over specified window does not have a positive rising absorption slope."
            )
        eg_ev = -intercept / slope
        fit_lo, fit_hi = float(e_sorted[mask][0]), float(e_sorted[mask][-1])
    else:
        eg_ev, fit_lo, fit_hi, r2 = _auto_find_tauc_edge(e_sorted, tauc_y)

    if not math.isfinite(eg_ev) or eg_ev <= 0.0:
        raise InsufficientSignalError(
            f"Extrapolated Tauc optical bandgap is non-positive ({eg_ev:.4g} eV); "
            "absorption edge may be outside the measured energy range.",
            hint="Inspect the spectrum or supply an explicit fit_window_ev.",
        )

    metrics = BandgapMetrics(
        transition=transition,
        eg_ev=eg_ev,
        fit_range_ev=(fit_lo, fit_hi),
        r_squared=r2,
    )

    updated = ir.model_copy(deep=True)
    updated.bandgap = metrics
    updated.provenance.append(
        ProvenanceStep(
            stage="bandgap",
            algorithm="tauc_linear_edge",
            params={
                "transition": transition,
                "exponent": exponent,
                "fit_range_ev": [fit_lo, fit_hi],
                "thickness_cm": thickness_cm,
            },
        )
    )
    return updated


def _linear_fit(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    slope, intercept = np.polyfit(x, y, 1)
    y_pred = slope * x + intercept
    ss_res = float(np.sum((y - y_pred) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-18 else 0.0
    return float(slope), float(intercept), float(r2)


def _auto_find_tauc_edge(e: np.ndarray, tauc_y: np.ndarray) -> tuple[float, float, float, float]:
    """Locate the steepest linear segment along the rising Tauc absorption edge."""
    n = e.size
    t_max = float(np.max(tauc_y))
    t_norm = tauc_y / t_max

    # Restrict candidate windows to the rising edge (10% .. 90% of max, before global max)
    peak_idx = int(np.argmax(tauc_y))
    if peak_idx < 5:
        peak_idx = n - 1

    edge_indices = np.where((np.arange(n) <= peak_idx) & (t_norm >= 0.08) & (t_norm <= 0.90))[0]
    if edge_indices.size < 5:
        edge_indices = np.arange(max(0, peak_idx - max(8, n // 5)), peak_idx + 1)
    if edge_indices.size < 4:
        raise InsufficientSignalError("Too few points on rising absorption edge for Tauc fit.")

    min_win = max(5, edge_indices.size // 4)
    max_win = max(min_win + 1, int(edge_indices.size * 0.75))

    best_score = -float("inf")
    best_result: tuple[float, float, float, float] | None = None

    # Evaluate candidate windows on the rising edge; favor high slope, strong linearity (R^2),
    # and physically valid intercept inside [0, e_window_low]
    step_w = max(1, (max_win - min_win) // 8)
    for win_len in range(min_win, min(max_win, edge_indices.size) + 1, step_w):
        for start_pos in range(0, edge_indices.size - win_len + 1):
            idx_slice = edge_indices[start_pos : start_pos + win_len]
            xw = e[idx_slice]
            yw = tauc_y[idx_slice]
            if float(xw[-1] - xw[0]) <= 1e-6:
                continue
            slope, intercept, r2 = _linear_fit(xw, yw)
            if slope <= 0.0 or r2 < 0.85:
                continue
            eg = -intercept / slope
            if eg <= 0.0 or eg >= float(xw[0]) + 0.25 * float(xw[-1] - xw[0]):
                continue
            # Normalized slope weighted by strong linearity and window coverage
            norm_slope = slope / t_max
            score = norm_slope * (r2**4) * math.sqrt(win_len)
            if score > best_score:
                best_score = score
                best_result = (eg, float(xw[0]), float(xw[-1]), r2)

    if best_result is None:
        # Fallback: direct fit across the active edge indices
        xw = e[edge_indices]
        yw = tauc_y[edge_indices]
        slope, intercept, r2 = _linear_fit(xw, yw)
        if slope <= 0.0:
            raise InsufficientSignalError(
                "Could not locate a positive rising absorption edge for Tauc bandgap fit."
            )
        eg = -intercept / slope
        return eg, float(xw[0]), float(xw[-1]), r2

    return best_result


__all__ = [
    "TaucTransition",
    "compute_tauc_bandgap",
]
