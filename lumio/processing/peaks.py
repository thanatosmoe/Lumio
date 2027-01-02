"""Peak detection and deterministic line-shape fitting (Gaussian, Lorentzian, Voigt)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

import numpy as np
from scipy.optimize import curve_fit, least_squares
from scipy.signal import find_peaks, peak_widths, savgol_filter
from scipy.special import voigt_profile

from ..errors import InsufficientSignalError
from ..schema import (
    DeconvolutionMetrics,
    DiagnosticWarning,
    OpticsIR,
    PeakFeature,
    ProvenanceStep,
)
from ._utils import require_1d_signal

PeakModel = Literal["none", "gaussian", "lorentzian", "voigt"]
DeconvModel = Literal["gaussian", "lorentzian", "voigt"]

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
    sig = require_1d_signal(ir, operation="Peak detection and fitting")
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

    sigma_out: float | None = None
    gamma_out: float | None = None
    offset_out: float | None = None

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
            sigma_out = sigma
            offset_out = offset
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
            gamma_out = gamma
            offset_out = offset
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
            sigma_out = sigma
            gamma_out = gamma
            offset_out = offset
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
        sigma=sigma_out,
        gamma=gamma_out,
        offset=offset_out,
    )


def _seed_deconv_centers(
    x: np.ndarray,
    y: np.ndarray,
    *,
    prominence: float | None,
    max_peaks: int,
    n_peaks: int | None,
) -> list[int]:
    """Deterministically seed peak indices via find_peaks plus negative 2nd-derivative shoulders."""
    n = x.size
    y_span = float(np.max(y) - np.min(y))
    eff_prom = prominence if prominence is not None else 0.04 * y_span
    min_sep = max(3, n // 40)

    idxs, props = find_peaks(y, prominence=eff_prom, distance=min_sep)
    proms = props.get("prominences", np.zeros(len(idxs), dtype=np.float64))
    order = np.argsort(proms)[::-1]
    selected: list[int] = [int(idxs[i]) for i in order[:max_peaks]]

    target_count = n_peaks if n_peaks is not None else len(selected)
    if len(selected) < max(target_count, 1) and n >= 11:
        # Supplement with smoothed negative 2nd-derivative local maxima to catch overlapping shoulders
        win = min(11, n if n % 2 == 1 else n - 1)
        if win >= 5:
            y_smooth = savgol_filter(y, window_length=win, polyorder=3)
            d2 = -np.gradient(np.gradient(y_smooth, x), x)
            # Only look where signal is meaningfully above baseline
            y_thresh = float(np.min(y)) + 0.12 * y_span
            d2_masked = np.where(y >= y_thresh, d2, 0.0)
            d2_span = float(np.max(d2_masked))
            if d2_span > 0.0:
                s_idxs, s_props = find_peaks(d2_masked, prominence=0.05 * d2_span, distance=min_sep)
                s_proms = s_props.get("prominences", np.zeros(len(s_idxs), dtype=np.float64))
                for i in np.argsort(s_proms)[::-1]:
                    cand = int(s_idxs[i])
                    if all(abs(cand - prev) >= min_sep for prev in selected):
                        selected.append(cand)
                        if len(selected) >= max(target_count, 1):
                            break

    if not selected:
        selected = [int(np.argmax(y))]

    cap = min(max_peaks, n_peaks) if n_peaks is not None else max_peaks
    return sorted(selected[:cap])


def deconvolve_peaks(
    ir: OpticsIR,
    *,
    model: DeconvModel = "gaussian",
    centers: Sequence[float] | None = None,
    n_peaks: int | None = None,
    prominence: float | None = None,
    max_peaks: int = 6,
    x_range: tuple[float, float] | None = None,
) -> OpticsIR:
    """Simultaneously fit multiple overlapping spectral peaks via bounded least-squares.

    Solves ``y(x) = c0 + sum_k f_k(x)`` globally so overlapping wings and unresolved
    shoulders (e.g., Raman D/G bands or PL exciton/defect doublets) yield accurate
    positions, FWHM, and relative area fractions. Never mutates ``ir.raw``.
    """
    sig = require_1d_signal(ir, operation="Multi-peak deconvolution")
    n_total = sig.point_count
    if n_total < 7:
        raise InsufficientSignalError(
            f"Multi-peak deconvolution requires at least 7 points (got {n_total})."
        )

    x_all = np.asarray(sig.x, dtype=np.float64)
    y_all = np.asarray(sig.y, dtype=np.float64)

    reversed_axis = bool(x_all[0] > x_all[-1])
    if reversed_axis:
        x_sorted = x_all[::-1]
        y_sorted = y_all[::-1]
    else:
        x_sorted = x_all
        y_sorted = y_all

    if x_range is not None:
        x_lo, x_hi = min(x_range[0], x_range[1]), max(x_range[0], x_range[1])
        mask = (x_sorted >= x_lo) & (x_sorted <= x_hi)
        x = x_sorted[mask]
        y = y_sorted[mask]
        if x.size < 7:
            raise InsufficientSignalError(
                f"Deconvolution window [{x_lo}, {x_hi}] contains only {x.size} points (need >= 7)."
            )
    else:
        x = x_sorted
        y = y_sorted
        x_lo, x_hi = float(x[0]), float(x[-1])

    y_span = float(np.max(y) - np.min(y))
    if y_span <= 0.0:
        raise InsufficientSignalError("Cannot deconvolve a flat signal with zero dynamic range.")

    dx_median = max(float(np.median(np.abs(np.diff(x)))), 1e-12)
    x_span = max(float(x[-1] - x[0]), dx_median)

    if centers is not None and len(centers) > 0:
        seed_centers = sorted(float(c) for c in centers if x[0] <= float(c) <= x[-1])[:max_peaks]
        if not seed_centers:
            raise InsufficientSignalError(
                f"None of the supplied seed centers fall within [{x[0]:.4g}, {x[-1]:.4g}]."
            )
        seed_idxs = [int(np.argmin(np.abs(x - c))) for c in seed_centers]
    else:
        seed_idxs = _seed_deconv_centers(
            x, y, prominence=prominence, max_peaks=max_peaks, n_peaks=n_peaks
        )
        seed_centers = [float(x[i]) for i in seed_idxs]

    m = len(seed_centers)
    params_per_peak = 4 if model == "voigt" else 3
    if x.size <= m * params_per_peak + 1:
        raise InsufficientSignalError(
            f"Not enough points ({x.size}) to deconvolve {m} {model} components."
        )

    c0_init = float(np.percentile(y, 5))
    # Estimate reasonable initial width from inter-peak spacing or overall span
    if m > 1:
        min_gap = min(
            max(seed_centers[k + 1] - seed_centers[k], 2.0 * dx_median) for k in range(m - 1)
        )
        default_w = max(0.35 * min_gap, 2.0 * dx_median)
    else:
        default_w = max(0.12 * x_span, 2.0 * dx_median)

    p0: list[float] = [c0_init]
    lb: list[float] = [float(np.min(y)) - 0.5 * y_span]
    ub: list[float] = [float(np.max(y))]

    for k, (c_seed, idx_seed) in enumerate(zip(seed_centers, seed_idxs, strict=True)):
        amp_seed = max(float(y[idx_seed]) - c0_init, 0.05 * y_span)
        # Allow center movement within half the distance to neighbors (or 25% span if single)
        left_bound = (
            max(float(x[0]), 0.5 * (seed_centers[k - 1] + c_seed))
            if k > 0
            else max(float(x[0]), c_seed - 0.25 * x_span)
        )
        right_bound = (
            min(float(x[-1]), 0.5 * (c_seed + seed_centers[k + 1]))
            if k + 1 < m
            else min(float(x[-1]), c_seed + 0.25 * x_span)
        )
        if left_bound >= right_bound:
            left_bound, right_bound = float(x[0]), float(x[-1])

        if model == "gaussian":
            sigma0 = max(default_w / (2.0 * _SQRT_2LN2), dx_median * 0.5)
            p0.extend([amp_seed, c_seed, sigma0])
            lb.extend([0.0, left_bound, dx_median * 0.1])
            ub.extend([y_span * 4.0, right_bound, x_span * 0.8])
        elif model == "lorentzian":
            gamma0 = max(default_w / 2.0, dx_median * 0.5)
            p0.extend([amp_seed, c_seed, gamma0])
            lb.extend([0.0, left_bound, dx_median * 0.1])
            ub.extend([y_span * 4.0, right_bound, x_span * 0.8])
        else:  # voigt
            sigma0 = max(default_w / 4.0, dx_median * 0.3)
            gamma0 = max(default_w / 4.0, dx_median * 0.3)
            v0 = float(voigt_profile(0.0, sigma0, gamma0))
            area0 = amp_seed / max(v0, 1e-12)
            p0.extend([area0, c_seed, sigma0, gamma0])
            lb.extend([0.0, left_bound, dx_median * 0.05, dx_median * 0.05])
            ub.extend([y_span * x_span * 4.0, right_bound, x_span * 0.6, x_span * 0.6])

    def _eval_composite(params: np.ndarray) -> np.ndarray:
        out = np.full_like(x, float(params[0]), dtype=np.float64)
        for k in range(m):
            base = 1 + k * params_per_peak
            if model == "gaussian":
                out = out + _gaussian(
                    x, float(params[base]), float(params[base + 1]), float(params[base + 2]), 0.0
                )
            elif model == "lorentzian":
                out = out + _lorentzian(
                    x, float(params[base]), float(params[base + 1]), float(params[base + 2]), 0.0
                )
            else:
                out = out + _voigt(
                    x,
                    float(params[base]),
                    float(params[base + 1]),
                    float(params[base + 2]),
                    float(params[base + 3]),
                    0.0,
                )
        return out

    def _residuals(params: np.ndarray) -> np.ndarray:
        return _eval_composite(params) - y

    p0_arr = np.asarray(p0, dtype=np.float64)
    lb_arr = np.asarray(lb, dtype=np.float64)
    ub_arr = np.asarray(ub, dtype=np.float64)
    # Guarantee strictly ordered bounds and valid interior initial guess
    ub_arr = np.maximum(ub_arr, lb_arr + 1e-6)
    eps = np.minimum(1e-9, 0.01 * (ub_arr - lb_arr))
    p0_arr = np.clip(p0_arr, lb_arr + eps, ub_arr - eps)

    res = least_squares(
        _residuals,
        x0=p0_arr,
        bounds=(lb_arr, ub_arr),
        method="trf",
        max_nfev=8000,
    )

    updated = ir.model_copy(deep=True)
    if not np.all(np.isfinite(res.x)):
        updated.warnings.append(
            DiagnosticWarning(
                code="deconvolution_failed",
                message=(
                    f"Global {model} deconvolution produced non-finite parameters; "
                    "try narrowing x_range or supplying explicit seed centers."
                ),
            )
        )
        updated.provenance.append(
            ProvenanceStep(
                stage="deconvolution",
                algorithm=f"global_{model}",
                params={"model": model, "components": m, "converged": False},
            )
        )
        return updated

    y_pred = _eval_composite(res.x)
    rmse = float(np.sqrt(np.mean((y - y_pred) ** 2)))
    r2 = _r_squared(y, y_pred)
    c0_fit = float(res.x[0])

    if not res.success and r2 < 0.5:
        updated.warnings.append(
            DiagnosticWarning(
                code="deconvolution_failed",
                message=(
                    f"Global {model} deconvolution failed to converge (R^2={r2:.3f}); "
                    "try narrowing x_range or supplying explicit seed centers."
                ),
            )
        )
        updated.provenance.append(
            ProvenanceStep(
                stage="deconvolution",
                algorithm=f"global_{model}",
                params={"model": model, "components": m, "converged": False, "r_squared": r2},
            )
        )
        return updated

    if not res.success:
        updated.warnings.append(
            DiagnosticWarning(
                code="deconvolution_not_converged",
                message=(
                    f"Global {model} deconvolution stopped before full convergence "
                    f"(R^2={r2:.4f}; {res.message}). Verify fitted parameters carefully."
                ),
            )
        )

    raw_components: list[dict[str, float | int | None]] = []
    for k in range(m):
        base = 1 + k * params_per_peak
        if model == "gaussian":
            amp = float(res.x[base])
            center = float(res.x[base + 1])
            sigma = float(res.x[base + 2])
            fwhm = 2.0 * _SQRT_2LN2 * sigma
            area = amp * sigma * _SQRT_2PI
            height_val = amp
            sigma_v: float | None = sigma
            gamma_v: float | None = None
        elif model == "lorentzian":
            amp = float(res.x[base])
            center = float(res.x[base + 1])
            gamma = float(res.x[base + 2])
            fwhm = 2.0 * gamma
            area = math.pi * amp * gamma
            height_val = amp
            sigma_v = None
            gamma_v = gamma
        else:
            area = float(res.x[base])
            center = float(res.x[base + 1])
            sigma = float(res.x[base + 2])
            gamma = float(res.x[base + 3])
            f_g = 2.0 * _SQRT_2LN2 * sigma
            f_l = 2.0 * gamma
            fwhm = 0.5346 * f_l + math.sqrt(0.2166 * f_l * f_l + f_g * f_g)
            height_val = float(area * voigt_profile(0.0, sigma, gamma))
            sigma_v = sigma
            gamma_v = gamma

        nearest_orig_idx = int(np.argmin(np.abs(x_all - center)))
        raw_components.append(
            {
                "index": nearest_orig_idx,
                "center": center,
                "height": height_val,
                "fwhm": fwhm,
                "area": area,
                "sigma": sigma_v,
                "gamma": gamma_v,
            }
        )

    raw_components.sort(key=lambda item: float(item["center"]))  # type: ignore[arg-type]
    total_area = sum(max(float(c["area"] or 0.0), 0.0) for c in raw_components)

    features: list[PeakFeature] = []
    for comp in raw_components:
        area_val = float(comp["area"] or 0.0)
        frac = (area_val / total_area) if total_area > 1e-18 else None
        features.append(
            PeakFeature(
                index=int(comp["index"]),  # type: ignore[arg-type]
                center=float(comp["center"]),  # type: ignore[arg-type]
                height=float(comp["height"]),  # type: ignore[arg-type]
                prominence=max(float(comp["height"]), 0.0),  # type: ignore[arg-type]
                fwhm=float(comp["fwhm"]),  # type: ignore[arg-type]
                area=area_val,
                model=model,
                r_squared=r2,
                area_fraction=min(max(frac, 0.0), 1.0) if frac is not None else None,
                sigma=float(comp["sigma"]) if comp["sigma"] is not None else None,
                gamma=float(comp["gamma"]) if comp["gamma"] is not None else None,
                offset=c0_fit,
            )
        )

    updated.peaks = features
    updated.deconvolution = DeconvolutionMetrics(
        model=model,
        component_count=len(features),
        offset=c0_fit,
        x_range=(float(x_lo), float(x_hi)),
        rmse=rmse,
        r_squared=r2,
    )
    updated.provenance.append(
        ProvenanceStep(
            stage="deconvolution",
            algorithm=f"global_{model}",
            params={
                "model": model,
                "components": len(features),
                "x_range": [float(x_lo), float(x_hi)],
                "rmse": rmse,
                "r_squared": r2,
            },
        )
    )
    return updated


__all__ = [
    "DeconvModel",
    "PeakModel",
    "deconvolve_peaks",
    "detect_and_fit_peaks",
]
