"""Deterministic CIE 1931 2-deg colorimetry, UCS u'v', Planckian CCT/Duv, and CIE 13.3 CRI (Ra, R9)."""

from __future__ import annotations

import math

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import minimize_scalar

from ..errors import AnalysisNotApplicableError, InsufficientSignalError
from ..schema import ColorimetryMetrics, DiagnosticWarning, OpticsIR, ProvenanceStep
from ._data.cie1931 import CIE1931_2DEG_5NM
from ._data.cie_tcs import CIE_DAYLIGHT_BASIS_10NM, CIE_TCS01_09_10NM
from ._utils import require_1d_signal, trapezoid_integral
from .units import convert_x_values

# Second radiation constant c2 = h*c/k_B in nm*K (CIE 1931 / CODATA: 1.4388e7 nm*K)
_PLANCK_C2_NM_K = 1.4388e7
# Maximum photopic luminous efficacy of radiation Km at 555 nm (SI exact definition)
_PHOTOPIC_KM_LM_W = 683.002

# Lazily cached 1 nm interpolated reference tables
_CMF_1NM_CACHE: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None
_TCS_1NM_CACHE: np.ndarray | None = None
_DAYLIGHT_1NM_CACHE: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None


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


def _get_tcs_1nm() -> np.ndarray:
    """Return (9, 401) array of CIE 13.3 TCS01-TCS09 spectral reflectances on 380-780 nm 1 nm grid."""
    global _TCS_1NM_CACHE
    if _TCS_1NM_CACHE is None:
        raw = np.asarray(CIE_TCS01_09_10NM, dtype=np.float64)
        wl_10 = raw[:, 0]
        wl_1 = np.arange(380.0, 781.0, 1.0, dtype=np.float64)
        rows = [np.clip(CubicSpline(wl_10, raw[:, i])(wl_1), 0.0, 1.0) for i in range(1, 10)]
        _TCS_1NM_CACHE = np.vstack(rows)
    return _TCS_1NM_CACHE


def _get_daylight_basis_1nm() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    global _DAYLIGHT_1NM_CACHE
    if _DAYLIGHT_1NM_CACHE is None:
        raw = np.asarray(CIE_DAYLIGHT_BASIS_10NM, dtype=np.float64)
        wl_10 = raw[:, 0]
        wl_1 = np.arange(380.0, 781.0, 1.0, dtype=np.float64)
        s0 = CubicSpline(wl_10, raw[:, 1])(wl_1)
        s1 = CubicSpline(wl_10, raw[:, 2])(wl_1)
        s2 = CubicSpline(wl_10, raw[:, 3])(wl_1)
        _DAYLIGHT_1NM_CACHE = (s0, s1, s2)
    return _DAYLIGHT_1NM_CACHE


def _xy_to_ucs_1960(x: float, y: float) -> tuple[float, float]:
    denom = -2.0 * x + 12.0 * y + 3.0
    if abs(denom) < 1e-12:
        return 0.0, 0.0
    return (4.0 * x) / denom, (6.0 * y) / denom


def _planckian_spd_1nm(temp_k: float) -> np.ndarray:
    wl, _, _, _ = _get_cmf_1nm()
    exponent = np.clip(_PLANCK_C2_NM_K / (wl * temp_k), 1e-6, 700.0)
    return np.power(wl, -5.0) / np.expm1(exponent)


def _daylight_spd_1nm(cct_k: float) -> np.ndarray:
    """Compute CIE 015 D-series standard daylight illuminant SPD for CCT in [4000, 25000] K."""
    t = max(4000.0, min(25000.0, cct_k))
    if t <= 7000.0:
        x_d = -4.6070e9 / (t**3) + 2.9678e6 / (t**2) + 0.09911e3 / t + 0.244063
    else:
        x_d = -2.0064e9 / (t**3) + 1.9018e6 / (t**2) + 0.24748e3 / t + 0.237040
    y_d = -3.000 * (x_d**2) + 2.870 * x_d - 0.275
    denom = 0.0241 + 0.2562 * x_d - 0.7341 * y_d
    m1 = (-1.3515 - 1.7703 * x_d + 5.9114 * y_d) / denom
    m2 = (0.0300 - 31.4424 * x_d + 30.0717 * y_d) / denom
    s0, s1, s2 = _get_daylight_basis_1nm()
    return np.clip(s0 + m1 * s1 + m2 * s2, 0.0, None)


def _planckian_uv_1960(temp_k: float) -> tuple[float, float]:
    wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    spd = _planckian_spd_1nm(temp_k)
    X = trapezoid_integral(spd * x_bar, wl)
    Y = trapezoid_integral(spd * y_bar, wl)
    Z = trapezoid_integral(spd * z_bar, wl)
    total = X + Y + Z
    if total <= 0.0:
        return 0.0, 0.0
    return _xy_to_ucs_1960(X / total, Y / total)


def _compute_cct_and_duv(cie_x: float, cie_y: float) -> tuple[float | None, float]:
    """Compute exact Planckian-locus CCT (K) and signed Duv in CIE 1960 UCS."""
    u_t, v_t = _xy_to_ucs_1960(cie_x, cie_y)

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

    if abs(duv) > 0.05 or t_opt <= 1005.0 or t_opt >= 39900.0:
        return None, duv
    return t_opt, duv


def _cd_transform(u: float, v: float) -> tuple[float, float]:
    c = (4.0 - u - 10.0 * v) / max(v, 1e-12)
    d = (1.708 * v + 0.404 - 1.481 * u) / max(v, 1e-12)
    return c, d


def _compute_cri_ra_r9(spd_1nm: np.ndarray, cct_k: float) -> tuple[float, float]:
    """Compute exact CIE 13.3-1995 General CRI (Ra) and special red index (R9)."""
    wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    tcs = _get_tcs_1nm()

    # Reference illuminant per CIE 13.3: Planckian (< 5000 K) or CIE Daylight (>= 5000 K)
    ref_spd = _planckian_spd_1nm(cct_k) if cct_k < 5000.0 else _daylight_spd_1nm(cct_k)

    # Normalize both SPDs to Y = 100
    y_k_norm = trapezoid_integral(spd_1nm * y_bar, wl)
    y_r_norm = trapezoid_integral(ref_spd * y_bar, wl)
    k_spd = spd_1nm * (100.0 / max(y_k_norm, 1e-18))
    r_spd = ref_spd * (100.0 / max(y_r_norm, 1e-18))

    def _xyz_to_uv(X: float, Y: float, Z: float) -> tuple[float, float]:
        s = X + Y + Z
        if s <= 1e-18:
            return 0.0, 0.0
        return _xy_to_ucs_1960(X / s, Y / s)

    # White point (u, v) for test (k) and reference (r)
    uk, vk = _xyz_to_uv(
        trapezoid_integral(k_spd * x_bar, wl),
        100.0,
        trapezoid_integral(k_spd * z_bar, wl),
    )
    ur, vr = _xyz_to_uv(
        trapezoid_integral(r_spd * x_bar, wl),
        100.0,
        trapezoid_integral(r_spd * z_bar, wl),
    )
    ck, dk = _cd_transform(uk, vk)
    cr, dr = _cd_transform(ur, vr)

    r_scores: list[float] = []
    for i in range(9):
        rho = tcs[i]
        # Test sample under test source
        Xk_i = trapezoid_integral(k_spd * rho * x_bar, wl)
        Yk_i = trapezoid_integral(k_spd * rho * y_bar, wl)
        Zk_i = trapezoid_integral(k_spd * rho * z_bar, wl)
        uk_i, vk_i = _xyz_to_uv(Xk_i, Yk_i, Zk_i)

        # von Kries chromatic adaptation (CIE 13.3 eq. 6-7)
        ck_i, dk_i = _cd_transform(uk_i, vk_i)
        c_ratio = (cr / max(ck, 1e-12)) * ck_i
        d_ratio = (dr / max(dk, 1e-12)) * dk_i
        denom_adapt = 16.518 + 1.481 * c_ratio - d_ratio
        uk_prime = (10.872 + 0.404 * c_ratio - 4.0 * d_ratio) / denom_adapt
        vk_prime = 5.520 / denom_adapt

        # Test sample under reference source
        Xr_i = trapezoid_integral(r_spd * rho * x_bar, wl)
        Yr_i = trapezoid_integral(r_spd * rho * y_bar, wl)
        Zr_i = trapezoid_integral(r_spd * rho * z_bar, wl)
        ur_i, vr_i = _xyz_to_uv(Xr_i, Yr_i, Zr_i)

        # CIE 1964 U*V*W* uniform color space
        Wk = 25.0 * (max(Yk_i, 0.0) ** (1.0 / 3.0)) - 17.0
        Uk = 13.0 * Wk * (uk_prime - ur)
        Vk = 13.0 * Wk * (vk_prime - vr)

        Wr = 25.0 * (max(Yr_i, 0.0) ** (1.0 / 3.0)) - 17.0
        Ur = 13.0 * Wr * (ur_i - ur)
        Vr = 13.0 * Wr * (vr_i - vr)

        delta_e = math.sqrt((Wk - Wr) ** 2 + (Uk - Ur) ** 2 + (Vk - Vr) ** 2)
        r_scores.append(100.0 - 4.6 * delta_e)

    ra = sum(r_scores[:8]) / 8.0
    r9 = r_scores[8]
    return float(ra), float(r9)


def _compute_dominant_and_purity(cie_x: float, cie_y: float) -> tuple[float | None, float | None]:
    """Compute dominant wavelength (nm) and excitation purity pe via ray from equal-energy white."""
    wx, wy = 1.0 / 3.0, 1.0 / 3.0
    dx = cie_x - wx
    dy = cie_y - wy
    dist_sample = math.hypot(dx, dy)
    if dist_sample < 1e-6:
        return None, 0.0

    wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    totals = x_bar + y_bar + z_bar
    valid = totals > 1e-12
    wl_v = wl[valid]
    sx = x_bar[valid] / totals[valid]
    sy = y_bar[valid] / totals[valid]

    best_t = float("inf")
    best_wl: float | None = None
    best_boundary_dist: float | None = None

    def _check_segment(
        x1: float, y1: float, x2: float, y2: float, wl_start: float | None, wl_end: float | None
    ) -> None:
        nonlocal best_t, best_wl, best_boundary_dist
        ex = x2 - x1
        ey = y2 - y1
        denom = dx * ey - dy * ex
        if abs(denom) < 1e-12:
            return
        rx = x1 - wx
        ry = y1 - wy
        t = (rx * ey - ry * ex) / denom
        u = (rx * dy - ry * dx) / denom
        if t > 0.0 and 0.0 <= u <= 1.0 and t < best_t:
            best_t = t
            ix = wx + t * dx
            iy = wy + t * dy
            best_boundary_dist = math.hypot(ix - wx, iy - wy)
            if wl_start is not None and wl_end is not None:
                best_wl = float(wl_start + u * (wl_end - wl_start))
            else:
                best_wl = None

    for i in range(len(wl_v) - 1):
        _check_segment(
            float(sx[i]),
            float(sy[i]),
            float(sx[i + 1]),
            float(sy[i + 1]),
            float(wl_v[i]),
            float(wl_v[i + 1]),
        )
    # Also intersect the line of purples (connecting 780 nm back to 380 nm) for purity on magentas
    _check_segment(float(sx[-1]), float(sy[-1]), float(sx[0]), float(sy[0]), None, None)

    purity: float | None = None
    if best_boundary_dist is not None and best_boundary_dist > 1e-9:
        purity = float(min(max(dist_sample / best_boundary_dist, 0.0), 1.0))

    return best_wl, purity


def compute_colorimetry(ir: OpticsIR) -> OpticsIR:
    """Compute CIE 1931 2-deg chromaticity, CIE 1976 u'v', Planckian CCT/Duv, and CIE 13.3 CRI (Ra, R9).

    Requires an X-axis convertible to nanometers (``nm``) with overlap in the visible
    band (380-780 nm). Emits a warning if the measured spectrum does not span 400-700 nm.
    """
    sig = require_1d_signal(ir, operation="CIE 1931 colorimetry")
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

    spd_pos = np.clip(spd, 0.0, None)
    if float(np.max(spd_pos)) <= 0.0:
        raise InsufficientSignalError(
            "Spectrum has no positive intensity values in the visible band for colorimetry."
        )

    cmf_wl, x_bar, y_bar, z_bar = _get_cmf_1nm()
    spd_1nm = np.interp(cmf_wl, wl, spd_pos, left=0.0, right=0.0)

    X = trapezoid_integral(spd_1nm * x_bar, cmf_wl)
    Y = trapezoid_integral(spd_1nm * y_bar, cmf_wl)
    Z = trapezoid_integral(spd_1nm * z_bar, cmf_wl)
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
    cri_ra: float | None = None
    cri_r9: float | None = None
    if cct_k is None:
        warnings.append(
            DiagnosticWarning(
                code="off_planckian_locus",
                message=(
                    f"Chromaticity (x={cie_x:.4f}, y={cie_y:.4f}, Duv={duv:+.4f}) lies far from "
                    "the Planckian locus (|Duv| > 0.05); CCT and CRI omitted as physically inapplicable."
                ),
            )
        )
    else:
        cri_ra, cri_r9 = _compute_cri_ra_r9(spd_1nm, cct_k)

    vis_mask = (wl >= 380.0) & (wl <= 780.0)
    wl_vis = wl[vis_mask]
    spd_vis = spd_pos[vis_mask]
    if wl_vis.size > 0 and float(np.max(spd_vis)) > 0.0:
        peak_wl = float(wl_vis[int(np.argmax(spd_vis))])
        area_vis = trapezoid_integral(spd_vis, wl_vis)
        centroid_wl = (
            float(trapezoid_integral(wl_vis * spd_vis, wl_vis) / area_vis)
            if area_vis > 0.0
            else peak_wl
        )
    else:
        peak_wl = float(cmf_wl[int(np.argmax(spd_1nm))])
        area_1nm = trapezoid_integral(spd_1nm, cmf_wl)
        centroid_wl = float(trapezoid_integral(cmf_wl * spd_1nm, cmf_wl) / area_1nm)

    dominant_wl, excitation_purity = _compute_dominant_and_purity(cie_x, cie_y)

    # Luminous Efficacy of Radiation (LER, lm/W): Km * integral(S * V) / integral(S)
    total_radiant = trapezoid_integral(spd_pos, wl)
    ler_lm_per_w: float | None = None
    if total_radiant > 1e-18:
        ler_lm_per_w = float(min(_PHOTOPIC_KM_LM_W * (Y / total_radiant), _PHOTOPIC_KM_LM_W))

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
        cri_ra=cri_ra,
        cri_r9=cri_r9,
        ler_lm_per_w=ler_lm_per_w,
        excitation_purity=excitation_purity,
    )

    updated = ir.model_copy(deep=True)
    updated.colorimetry = metrics
    updated.warnings.extend(warnings)
    updated.provenance.append(
        ProvenanceStep(
            stage="colorimetry",
            algorithm="cie1931_2deg_planckian_cri13_3",
            params={"observer": "CIE1931_2deg", "grid_step_nm": 1.0, "cri": cri_ra is not None},
        )
    )
    return updated


__all__ = ["compute_colorimetry"]
