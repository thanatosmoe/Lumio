"""Deterministic CIE 1931 2-degree colorimetry, UCS u'v', Planckian CCT/Duv, and dominant wavelength."""

from __future__ import annotations

import math

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import minimize_scalar

from ..errors import AnalysisNotApplicableError, InsufficientSignalError
from ..schema import ColorimetryMetrics, DiagnosticWarning, OpticsIR, ProvenanceStep
from ._data.cie1931 import CIE1931_2DEG_5NM
from .units import convert_x_values

# Second radiation constant c2 = h*c/k_B in nm*K (CIE 1931 / CODATA 2018: 1.4388e7 nm*K)
_PLANCK_C2_NM_K = 1.4388e7

# Fine 1 nm CIE 1931 observer grid cached lazily on first call
_CMF_1NM_CACHE: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None


def _get_cmf_1nm() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    global _CMF_1NM_CACHE
    if _CMF_1NM_CACHE is None:
        raw = np.asarray(CIE1931_2DEG_5NM, dtype=np.float64)
        wl_5 = raw[:, 0]
        wl_1 = np.arange(380.0, 781.0, 1.0, dtype=np.float64)
        x_bar = np.clip(CubicSpline(wl_5, raw[:, 1])(wl_1), 0.0, None)
        y_bar = np.clip(CubicSpline(wl_5, raw[:, 2])(wl_1), 0.0, None)
        z_bar = np.clip(CubicSpline(wl_5, raw[:, 3])(wl_1), 0.0, None)
        _CMF_1NM_CACHE = (wl_1, x_bar, y_bar, z_bar)
    return _CMF_1NM_CACHE


def _xy_to_ucs_1960(x: float, y: float) -> tuple[float, float]:
    denom = -2.0 * x + 12.0 * y + 3.0
    if abs(denom) < 1e-12:
        return 0.0, 0.0
    return (4.0 * x) / denom, (6.0 * y) / denom


def _planckian_uv_1960(temp_k: float) -> tuple[float, float]:
    wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    exponent = np.clip(_PLANCK_C2_NM_K / (wl * temp_k), 1e-6, 700.0)
    spd = np.power(wl, -5.0) / np.expm1(exponent)
    X = float(np.trapezoid(spd * x_bar, wl))
    Y = float(np.trapezoid(spd * y_bar, wl))
    Z = float(np.trapezoid(spd * z_bar, wl))
    total = X + Y + Z
    if total <= 0.0:
        return 0.0, 0.0
    return _xy_to_ucs_1960(X / total, Y / total)


def _compute_cct_and_duv(cie_x: float, cie_y: float) -> tuple[float | None, float]:
    """Compute exact Planckian-locus CCT (K) and signed Duv in CIE 1960 UCS."""
    u_t, v_t = _xy_to_ucs_1960(cie_x, cie_y)

    # Coarse log-spaced grid search over 1000 K - 40000 K
    grid_t = np.geomspace(1000.0, 40000.0, 80)
    best_idx = 0
    best_d2 = float("inf")
    for idx, t_val in enumerate(grid_t):
        u_p, v_p = _planckian_uv_1960(float(t_val))
        d2 = (u_t - u_p) ** 2 + (v_t - v_p) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_idx = idx

    lo_t = float(grid_t[max(0, best_idx - 2)])
    hi_t = float(grid_t[min(len(grid_t) - 1, best_idx + 2)])

    def _dist_sq(t_val: float) -> float:
        u_p, v_p = _planckian_uv_1960(t_val)
        return (u_t - u_p) ** 2 + (v_t - v_p) ** 2

    res = minimize_scalar(_dist_sq, bounds=(lo_t, hi_t), method="bounded")
    t_opt = float(res.x)
    u_p, v_p = _planckian_uv_1960(t_opt)
    dist = math.hypot(u_t - u_p, v_t - v_p)
    sign = 1.0 if (v_t - v_p) >= 0.0 else -1.0
    duv = sign * dist

    # CIE defines CCT meaningfully within |Duv| <= 0.05 of the Planckian locus
    if abs(duv) > 0.05 or t_opt <= 1005.0 or t_opt >= 39900.0:
        return None, duv
    return t_opt, duv


def _compute_dominant_wavelength(cie_x: float, cie_y: float) -> float | None:
    """Compute dominant wavelength (nm) via ray intersection from equal-energy white (1/3, 1/3)."""
    wx, wy = 1.0 / 3.0, 1.0 / 3.0
    dx = cie_x - wx
    dy = cie_y - wy
    if math.hypot(dx, dy) < 1e-6:
        return None

    wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    totals = x_bar + y_bar + z_bar
    valid = totals > 1e-12
    wl_v = wl[valid]
    sx = x_bar[valid] / totals[valid]
    sy = y_bar[valid] / totals[valid]

    # Ray P(t) = W + t * (dx, dy), t > 0 intersects segment S[i] + u * (S[i+1] - S[i]), u in [0, 1]
    best_t = float("inf")
    best_wl: float | None = None
    for i in range(len(wl_v) - 1):
        ex = sx[i + 1] - sx[i]
        ey = sy[i + 1] - sy[i]
        denom = dx * ey - dy * ex
        if abs(denom) < 1e-12:
            continue
        rx = sx[i] - wx
        ry = sy[i] - wy
        t = (rx * ey - ry * ex) / denom
        u = (rx * dy - ry * dx) / denom
        if t > 0.0 and 0.0 <= u <= 1.0 and t < best_t:
            best_t = t
            best_wl = float(wl_v[i] + u * (wl_v[i + 1] - wl_v[i]))

    return best_wl


def compute_colorimetry(ir: OpticsIR) -> OpticsIR:
    """Compute CIE 1931 2-deg chromaticity, CIE 1976 u'v', Planckian CCT/Duv, and spectral metrics.

    Requires an X-axis convertible to nanometers (``nm``) with overlap in the visible
    band (380-780 nm). Emits a warning if the measured spectrum does not span 400-700 nm.
    """
    sig = ir.active_signal
    if sig.x_axis.unit == "unknown":
        raise AnalysisNotApplicableError(
            "CIE 1931 colorimetry requires a known spectral X-axis unit convertible to nm.",
            hint="Pass --x-unit nm (or another supported spectral unit).",
        )
    if "raman" in sig.x_axis.label.lower() and ir.instrument.excitation_wavelength_nm is None:
        raise AnalysisNotApplicableError(
            "CIE 1931 colorimetry cannot be computed directly on Raman shift without excitation wavelength.",
            hint="Provide --excitation-nm if you intend to analyze absolute emission wavelengths.",
        )

    x_arr = np.asarray(sig.x, dtype=np.float64)
    y_arr = np.asarray(sig.y, dtype=np.float64)
    if sig.x_axis.unit != "nm":
        wl_raw = convert_x_values(
            x_arr,
            sig.x_axis.unit,
            "nm",
            is_raman_shift="raman" in sig.x_axis.label.lower(),
            excitation_wavelength_nm=ir.instrument.excitation_wavelength_nm,
        )
    else:
        wl_raw = x_arr

    order = np.argsort(wl_raw, kind="mergesort")
    wl = wl_raw[order]
    spd = y_arr[order]

    # Check overlap with visible window [380, 780] nm
    vis_lo = max(380.0, float(wl[0]))
    vis_hi = min(780.0, float(wl[-1]))
    if vis_hi - vis_lo < 10.0:
        raise InsufficientSignalError(
            f"Spectrum range [{wl[0]:.1f}, {wl[-1]:.1f}] nm has insufficient overlap with visible band (380-780 nm).",
        )

    warnings: list[DiagnosticWarning] = []
    if float(wl[0]) > 400.0 or float(wl[-1]) < 700.0:
        warnings.append(
            DiagnosticWarning(
                code="partial_visible_coverage",
                message=(
                    f"Spectrum spans [{wl[0]:.1f}, {wl[-1]:.1f}] nm and does not cover full "
                    "400-700 nm visible range; chromaticity values outside measured bounds are zero-padded."
                ),
            )
        )

    # Clip negative baseline noise to zero for physically non-negative spectral power distribution
    spd_pos = np.clip(spd, 0.0, None)
    if float(np.max(spd_pos)) <= 0.0:
        raise InsufficientSignalError(
            "Spectrum has no positive intensity values in the visible band for colorimetry."
        )

    cmf_wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    spd_1nm = np.interp(cmf_wl, wl, spd_pos, left=0.0, right=0.0)

    X = float(np.trapezoid(spd_1nm * x_bar, cmf_wl))
    Y = float(np.trapezoid(spd_1nm * y_bar, cmf_wl))
    Z = float(np.trapezoid(spd_1nm * z_bar, cmf_wl))
    total = X + Y + Z
    if total <= 1e-18:
        raise InsufficientSignalError(
            "Integrated CIE tristimulus sum X+Y+Z is zero over 380-780 nm."
        )

    cie_x = X / total
    cie_y = Y / total
    u_1960, v_1960 = _xy_to_ucs_1960(cie_x, cie_y)
    cie_u_prime = u_1960
    cie_v_prime = 1.5 * v_1960

    cct_k, duv = _compute_cct_and_duv(cie_x, cie_y)
    if cct_k is None:
        warnings.append(
            DiagnosticWarning(
                code="off_planckian_locus",
                message=(
                    f"Chromaticity (x={cie_x:.4f}, y={cie_y:.4f}, Duv={duv:+.4f}) lies far from "
                    "the Planckian locus (|Duv| > 0.05); CCT omitted as physically inapplicable."
                ),
            )
        )

    vis_mask = (wl >= 380.0) & (wl <= 780.0)
    wl_vis = wl[vis_mask]
    spd_vis = spd_pos[vis_mask]
    if wl_vis.size > 0 and float(np.max(spd_vis)) > 0.0:
        peak_wl = float(wl_vis[int(np.argmax(spd_vis))])
        area_vis = float(np.trapezoid(spd_vis, wl_vis))
        centroid_wl = (
            float(np.trapezoid(wl_vis * spd_vis, wl_vis) / area_vis) if area_vis > 0.0 else peak_wl
        )
    else:
        peak_wl = float(cmf_wl[int(np.argmax(spd_1nm))])
        area_1nm = float(np.trapezoid(spd_1nm, cmf_wl))
        centroid_wl = float(np.trapezoid(cmf_wl * spd_1nm, cmf_wl) / area_1nm)

    dominant_wl = _compute_dominant_wavelength(cie_x, cie_y)

    metrics = ColorimetryMetrics(
        cie_x=cie_x,
        cie_y=cie_y,
        cie_u_prime=cie_u_prime,
        cie_v_prime=cie_v_prime,
        cct_k=cct_k,
        duv=duv,
        peak_wavelength_nm=peak_wl,
        centroid_wavelength_nm=centroid_wl,
        dominant_wavelength_nm=dominant_wl,
    )

    updated = ir.model_copy(deep=True)
    updated.colorimetry = metrics
    updated.warnings.extend(warnings)
    updated.provenance.append(
        ProvenanceStep(
            stage="colorimetry",
            algorithm="cie1931_2deg_planckian",
            params={"observer": "CIE1931_2deg", "grid_step_nm": 1.0},
        )
    )
    return updated


__all__ = ["compute_colorimetry"]
