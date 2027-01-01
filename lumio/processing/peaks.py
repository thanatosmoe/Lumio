"""Peak detection and deterministic line-shape fitting (Gaussian, Lorentzian, Voigt)."""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from scipy.optimize import curve_fit
from scipy.signal import find_peaks, peak_widths
from scipy.special import voigt_profile

from ..errors import InsufficientSignalError
from ..schema import DiagnosticWarning, OpticsIR, PeakFeature, ProvenanceStep

PeakModel = Literal["none", "gaussian", "lorentzian", "voigt"]

_SQRT_2LN2 = math.sqrt(2.0 * math.log(2.0))
_SQRT_2PI = math.sqrt(2.0 * math.pi)


def _gaussian(x: np.ndarray, amp: float, center: float, sigma: float, offset: float) -> np.ndarray:
    return amp * np.exp(-0.5 * ((x - center) / sigma) ** 2) + offset


def _lorentzian(
    x: np.ndarray, amp: float, center: float, gamma: float, offset: float
) -> np.ndarray:
    return amp * (gamma**2) / ((x - center) ** 2 + gamma**2) + offset


def _voigt(
    x: np.ndarray, area: float, center: float, sigma: float, gamma: float, offset: float
) -> np.ndarray:
    return area * voigt_profile(x - center, sigma, gamma) + offset


def _r_squared(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    ss_res = float(np.sum((y_true - y_pred) ** 2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    if ss_tot <= 1e-18:
        return 1.0 if ss_res <= 1e-18 else 0.0
    return 1.0 - ss_res / ss_tot


def detect_and_fit_peaks(
    ir: OpticsIR,
    *,
    model: PeakModel = "gaussian",
    prominence: float | None = None,
    height: float | None = None,
    distance: int | None = None,
    max_peaks: int = 20,
    window_factor: float = 3.0,
) -> OpticsIR:
    """Detect spectral peaks and optionally fit Gaussian, Lorentzian, or Voigt profiles.

    If a local nonlinear least-squares fit fails to converge, retains the detected
    peak apex with ``model="none"`` and records a structured ``DiagnosticWarning``.
    """
    sig = ir.active_signal
    n = sig.point_count
    if n < 5:
        raise InsufficientSignalError(
            f"Peak detection requires at least 5 points (got {n}).",
        )

    x_raw = np.asarray(sig.x, dtype=np.float64)
    y_raw = np.asarray(sig.y, dtype=np.float64)

    # Sort ascending internally for consistent width & window math, while mapping original indices
    reversed_axis = bool(x_raw[0] > x_raw[-1])
    if reversed_axis:
        x = x_raw[::-1]
        y = y_raw[::-1]
    else:
        x = x_raw
        y = y_raw

    y_span = float(np.max(y) - np.min(y))
    if y_span <= 0.0:
        updated = ir.model_copy(deep=True)
        updated.peaks = []
        updated.warnings.append(
            DiagnosticWarning(
                code="flat_signal",
                message="Signal has zero dynamic range; no peaks detected.",
            )
        )
        updated.provenance.append(
            ProvenanceStep(
                stage="peaks",
                algorithm=f"find_peaks+{model}",
                params={"found": 0, "model": model},
            )
        )
        return updated

    eff_prominence = prominence if prominence is not None else 0.05 * y_span
    peak_kwargs: dict[str, float | int] = {"prominence": eff_prominence}
    if height is not None:
        peak_kwargs["height"] = height
    if distance is not None and distance >= 1:
        peak_kwargs["distance"] = distance

    indices, props = find_peaks(y, **peak_kwargs)
    prominences = props.get("prominences", np.zeros(len(indices), dtype=np.float64))

    # Rank by prominence descending if more peaks than max_peaks
    if len(indices) > max_peaks:
        top_order = np.argsort(prominences)[::-1][:max_peaks]
        top_order = np.sort(top_order)
        indices = indices[top_order]
        prominences = prominences[top_order]

    # Estimate half-maximum widths in sample coordinates and map to X units
    if len(indices) > 0:
        widths_samples, _width_heights, left_ips, right_ips = peak_widths(
            y, indices, rel_height=0.5
        )
    else:
        widths_samples = np.array([], dtype=np.float64)
        left_ips = np.array([], dtype=np.float64)
        right_ips = np.array([], dtype=np.float64)

    dx_median = float(np.median(np.abs(np.diff(x))))
    dx_median = max(dx_median, 1e-12)

    features: list[PeakFeature] = []
    warnings: list[DiagnosticWarning] = []

    for k, idx in enumerate(indices):
        idx_int = int(idx)
        orig_idx = (n - 1 - idx_int) if reversed_axis else idx_int
        x0_init = float(x[idx_int])
        y0_init = float(y[idx_int])
        prom = float(prominences[k])

        x_left = float(np.interp(left_ips[k], np.arange(n), x))
        x_right = float(np.interp(right_ips[k], np.arange(n), x))
        fwhm_est = abs(x_right - x_left)
        if not math.isfinite(fwhm_est) or fwhm_est <= 0.0:
            fwhm_est = max(float(widths_samples[k]) * dx_median, dx_median)

        if model == "none":
            features.append(
                PeakFeature(
                    index=orig_idx,
                    center=x0_init,
                    height=y0_init,
                    prominence=prom,
                    fwhm=fwhm_est if fwhm_est > 0 else None,
                    area=None,
                    model="none",
                    r_squared=None,
                )
            )
            continue

        # Local fitting window centered at peak, clipped at inter-peak valleys to prevent
        # neighboring peaks from contaminating single-peak line-shape fits.
        half_win = max(window_factor * fwhm_est, 4.0 * dx_median)
        win_lo = x0_init - half_win
        win_hi = x0_init + half_win
        if k > 0:
            prev_idx = int(indices[k - 1])
            if prev_idx < idx_int:
                valley_left = prev_idx + int(np.argmin(y[prev_idx : idx_int + 1]))
                win_lo = max(win_lo, float(x[valley_left]))
        if k + 1 < len(indices):
            next_idx = int(indices[k + 1])
            if next_idx > idx_int:
                valley_right = idx_int + int(np.argmin(y[idx_int : next_idx + 1]))
                win_hi = min(win_hi, float(x[valley_right]))

        win_mask = (x >= win_lo) & (x <= win_hi)
        xw = x[win_mask]
        yw = y[win_mask]

        min_pts = 5 if model == "voigt" else 4
        if xw.size < min_pts:
            # Expand to nearest points around apex
            lo = max(0, idx_int - max(min_pts, 4))
            hi = min(n, idx_int + max(min_pts, 4) + 1)
            xw = x[lo:hi]
            yw = y[lo:hi]

        fitted = _fit_single_peak(
            xw=xw,
            yw=yw,
            model=model,
            orig_idx=orig_idx,
            x0_init=x0_init,
            y0_init=y0_init,
            prom=prom,
            fwhm_est=fwhm_est,
            dx_median=dx_median,
        )
        if fitted is None:
            warnings.append(
                DiagnosticWarning(
                    code="peak_fit_failed",
                    message=(
                        f"{model.capitalize()} fit failed to converge near x={x0_init:.4g} "
                        f"{sig.x_axis.unit}; retained raw peak apex."
                    ),
                )
            )
            features.append(
                PeakFeature(
                    index=orig_idx,
                    center=x0_init,
                    height=y0_init,
                    prominence=prom,
                    fwhm=fwhm_est if fwhm_est > 0 else None,
                    area=None,
                    model="none",
                    r_squared=None,
                )
            )
        else:
            features.append(fitted)

    updated = ir.model_copy(deep=True)
    updated.peaks = features
    updated.warnings.extend(warnings)
    updated.provenance.append(
        ProvenanceStep(
            stage="peaks",
            algorithm=f"find_peaks+{model}",
            params={
                "model": model,
                "prominence": float(eff_prominence),
                "max_peaks": max_peaks,
                "found": len(features),
            },
        )
    )
    return updated


def _fit_single_peak(
    *,
    xw: np.ndarray,
    yw: np.ndarray,
    model: PeakModel,
    orig_idx: int,
    x0_init: float,
    y0_init: float,
    prom: float,
    fwhm_est: float,
    dx_median: float,
) -> PeakFeature | None:
    offset_init = float(np.min(yw))
    amp_init = max(y0_init - offset_init, prom, 1e-9)
    x_span = max(float(xw[-1] - xw[0]), dx_median)
    center_lo = max(float(xw[0]), x0_init - 0.5 * fwhm_est - dx_median)
    center_hi = min(float(xw[-1]), x0_init + 0.5 * fwhm_est + dx_median)
    if center_lo >= center_hi:
        center_lo, center_hi = float(xw[0]), float(xw[-1])

    try:
        if model == "gaussian":
            sigma_init = max(fwhm_est / (2.0 * _SQRT_2LN2), dx_median * 0.5)
            p0 = [amp_init, x0_init, sigma_init, offset_init]
            bounds = (
                [0.0, center_lo, dx_median * 0.05, -np.inf],
                [np.inf, center_hi, x_span * 2.0, np.inf],
            )
            popt, _ = curve_fit(_gaussian, xw, yw, p0=p0, bounds=bounds, maxfev=4000)
            amp, center, sigma, offset = (float(v) for v in popt)
            y_pred = _gaussian(xw, amp, center, sigma, offset)
            fwhm = 2.0 * _SQRT_2LN2 * sigma
            area = amp * sigma * _SQRT_2PI
            height_val = amp
        elif model == "lorentzian":
            gamma_init = max(fwhm_est / 2.0, dx_median * 0.5)
            p0 = [amp_init, x0_init, gamma_init, offset_init]
            bounds = (
                [0.0, center_lo, dx_median * 0.05, -np.inf],
                [np.inf, center_hi, x_span * 2.0, np.inf],
            )
            popt, _ = curve_fit(_lorentzian, xw, yw, p0=p0, bounds=bounds, maxfev=4000)
            amp, center, gamma, offset = (float(v) for v in popt)
            y_pred = _lorentzian(xw, amp, center, gamma, offset)
            fwhm = 2.0 * gamma
            area = math.pi * amp * gamma
            height_val = amp
        elif model == "voigt":
            sigma_init = max(fwhm_est / 4.0, dx_median * 0.3)
            gamma_init = max(fwhm_est / 4.0, dx_median * 0.3)
            v0 = float(voigt_profile(0.0, sigma_init, gamma_init))
            area_init = amp_init / max(v0, 1e-12)
            p0 = [area_init, x0_init, sigma_init, gamma_init, offset_init]
            bounds = (
                [0.0, center_lo, dx_median * 0.02, dx_median * 0.02, -np.inf],
                [np.inf, center_hi, x_span * 2.0, x_span * 2.0, np.inf],
            )
            popt, _ = curve_fit(_voigt, xw, yw, p0=p0, bounds=bounds, maxfev=6000)
            area, center, sigma, gamma, offset = (float(v) for v in popt)
            y_pred = _voigt(xw, area, center, sigma, gamma, offset)
            f_g = 2.0 * _SQRT_2LN2 * sigma
            f_l = 2.0 * gamma
            # Olivero-Longbothum (1977) approximation (< 0.02% max error)
            fwhm = 0.5346 * f_l + math.sqrt(0.2166 * f_l * f_l + f_g * f_g)
            height_val = float(area * voigt_profile(0.0, sigma, gamma))
        else:  # pragma: no cover
            return None
    except Exception:
        return None

    r2 = _r_squared(yw, y_pred)
    if not all(math.isfinite(v) for v in (center, height_val, fwhm, area, r2)) or fwhm <= 0.0:
        return None

    return PeakFeature(
        index=orig_idx,
        center=center,
        height=height_val,
        prominence=prom,
        fwhm=fwhm,
        area=area,
        model=model,
        r_squared=r2,
    )


__all__ = [
    "PeakModel",
    "detect_and_fit_peaks",
]
