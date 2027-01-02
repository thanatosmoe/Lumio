"""Exact Fresnel Transfer-Matrix Method (TMM) solver and thin-film thickness fitting."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

import numpy as np
from scipy.optimize import least_squares, minimize_scalar

from ..errors import AnalysisNotApplicableError, InsufficientSignalError
from ..schema import DiagnosticWarning, OpticsIR, ProvenanceStep, ThinFilmMetrics
from ._utils import require_1d_signal
from .units import convert_x_values

Polarization = Literal["s", "p", "unpolarized"]
DispersionModel = Literal["constant", "cauchy", "sellmeier"]

# Built-in transparent optical thin-film / substrate dispersion presets
# Sellmeier: n^2(lam_um) = 1 + sum_i (B_i * lam_um^2 / (lam_um^2 - C_i))
# Cauchy:    n(lam_um)   = A + B / lam_um^2 + C / lam_um^4
_SELLMEIER_PRESETS: dict[str, tuple[tuple[float, ...], tuple[float, ...]]] = {
    # Malitson (1965) Fused Silica SiO2 (0.21 - 3.71 um)
    "SiO2": (
        (0.6961663, 0.4079426, 0.8974794),
        (0.0684043**2, 0.1162414**2, 9.896161**2),
    ),
    # Schott N-BK7 borosilicate glass
    "BK7": (
        (1.03961212, 0.231792344, 1.01046945),
        (0.00600069867, 0.0200179144, 103.560653),
    ),
}

_CAUCHY_PRESETS: dict[str, tuple[float, float, float]] = {
    # Typical amorphous/anatase TiO2 thin film
    "TiO2": (2.271, 0.036, 0.002),
    # LPCVD/PECVD Si3N4 thin film
    "Si3N4": (1.976, 0.015, 0.0),
    # Crystalline Si real-index approximation (visible-NIR, > 500 nm)
    "Si": (3.420, 0.145, 0.015),
}

OPTICAL_MATERIALS: tuple[str, ...] = tuple(sorted([*_SELLMEIER_PRESETS, *_CAUCHY_PRESETS]))


def cauchy_index(
    wavelengths_nm: np.ndarray,
    a: float,
    b_um2: float = 0.0,
    c_um4: float = 0.0,
) -> np.ndarray:
    """Evaluate real Cauchy dispersion ``n(lambda) = A + B/lam_um^2 + C/lam_um^4``."""
    wl_um = np.asarray(wavelengths_nm, dtype=np.float64) / 1000.0
    inv2 = 1.0 / (wl_um * wl_um)
    return a + b_um2 * inv2 + c_um4 * (inv2 * inv2)


def sellmeier_index(
    wavelengths_nm: np.ndarray,
    b_coeffs: Sequence[float],
    c_um2_coeffs: Sequence[float],
) -> np.ndarray:
    """Evaluate real Sellmeier dispersion ``n(lambda) = sqrt(1 + sum B_i lam^2 / (lam^2 - C_i))``."""
    wl_um2 = (np.asarray(wavelengths_nm, dtype=np.float64) / 1000.0) ** 2
    n2 = np.ones_like(wl_um2, dtype=np.float64)
    for b_i, c_i in zip(b_coeffs, c_um2_coeffs, strict=True):
        n2 = n2 + (b_i * wl_um2) / (wl_um2 - c_i)
    return np.sqrt(np.clip(n2, 1.0, None))


def resolve_material_index(
    material: str, wavelengths_nm: np.ndarray
) -> tuple[np.ndarray, DispersionModel, tuple[float, float, float] | None]:
    """Resolve a built-in optical material preset to wavelength-dependent ``n(lambda)``."""
    lookup = {k.lower(): k for k in OPTICAL_MATERIALS}
    canonical = lookup.get(material.strip().lower())
    if canonical is None:
        raise ValueError(
            f"Unknown optical material preset {material!r}. Available: {', '.join(OPTICAL_MATERIALS)}."
        )
    if canonical in _SELLMEIER_PRESETS:
        b_c, c_c = _SELLMEIER_PRESETS[canonical]
        return sellmeier_index(wavelengths_nm, b_c, c_c), "sellmeier", None
    a, b_um2, c_um4 = _CAUCHY_PRESETS[canonical]
    return cauchy_index(wavelengths_nm, a, b_um2, c_um4), "cauchy", (a, b_um2, c_um4)


def _cos_theta_branch(
    n_inc: float, sin_theta_inc: float, n_layer: np.ndarray | complex
) -> np.ndarray:
    n_arr = np.asarray(n_layer, dtype=np.complex128)
    val = np.sqrt(1.0 - (n_inc * sin_theta_inc / n_arr) ** 2 + 0j)
    # Enforce physically decaying branch Im(n * cos(theta)) >= 0 elementwise
    flip = np.imag(n_arr * val) < 0.0
    return np.where(flip, -val, val)


def compute_tmm_spectrum(
    wavelengths_nm: np.ndarray,
    layers: Sequence[tuple[complex | float | np.ndarray, float]],
    *,
    n_ambient: float = 1.0,
    n_substrate: complex | float | np.ndarray = 1.52,
    angle_deg: float = 0.0,
    polarization: Polarization = "unpolarized",
) -> tuple[np.ndarray, np.ndarray]:
    """Compute exact reflectance R(lambda) and transmittance T(lambda) via 2x2 Transfer-Matrix Method.

    Args:
        wavelengths_nm: 1D array of positive vacuum wavelengths in nanometers.
        layers: Ordered sequence of ``(n_complex_or_array, thickness_nm)`` from incident medium
            toward substrate. Each ``n`` may be a scalar or a 1D array matching ``wavelengths_nm``.
        n_ambient: Real refractive index of the incident half-space (default 1.0 air).
        n_substrate: Refractive index of the exit substrate half-space (scalar or 1D array).
        angle_deg: Angle of incidence in degrees in ``[0, 90)``.
        polarization: ``"s"``, ``"p"``, or ``"unpolarized"`` (average of s and p).

    Returns:
        Tuple ``(R, T)`` of fractional reflectance and transmittance arrays in ``[0, 1]``.
    """
    wl = np.asarray(wavelengths_nm, dtype=np.float64)
    if wl.ndim != 1 or wl.size == 0 or np.any(wl <= 0.0):
        raise ValueError("wavelengths_nm must be a non-empty 1D array of positive floats.")
    if not (0.0 <= angle_deg < 90.0):
        raise ValueError("angle_deg must satisfy 0 <= angle_deg < 90.")
    if n_ambient <= 0.0:
        raise ValueError("n_ambient must be > 0.")

    if polarization == "unpolarized":
        r_s, t_s = compute_tmm_spectrum(
            wl,
            layers,
            n_ambient=n_ambient,
            n_substrate=n_substrate,
            angle_deg=angle_deg,
            polarization="s",
        )
        r_p, t_p = compute_tmm_spectrum(
            wl,
            layers,
            n_ambient=n_ambient,
            n_substrate=n_substrate,
            angle_deg=angle_deg,
            polarization="p",
        )
        return 0.5 * (r_s + r_p), 0.5 * (t_s + t_p)

    theta_0 = math.radians(angle_deg)
    sin_0 = math.sin(theta_0)
    cos_0 = math.cos(theta_0)
    n_sub_arr = np.broadcast_to(np.asarray(n_substrate, dtype=np.complex128), wl.shape)
    cos_s = _cos_theta_branch(n_ambient, sin_0, n_sub_arr)

    if polarization == "s":
        eta_0 = complex(n_ambient * cos_0)
        eta_s = n_sub_arr * cos_s
    else:
        eta_0 = complex(n_ambient / cos_0)
        eta_s = n_sub_arr / cos_s

    # Vectorized 2x2 characteristic matrix accumulation over wavelengths
    m00 = np.ones(wl.size, dtype=np.complex128)
    m01 = np.zeros(wl.size, dtype=np.complex128)
    m10 = np.zeros(wl.size, dtype=np.complex128)
    m11 = np.ones(wl.size, dtype=np.complex128)

    for n_val, d_nm in layers:
        if d_nm < 0.0:
            raise ValueError("Layer thickness_nm must be >= 0.")
        n_arr = np.broadcast_to(np.asarray(n_val, dtype=np.complex128), wl.shape)
        cos_j = _cos_theta_branch(n_ambient, sin_0, n_arr)
        eta_j = (n_arr * cos_j) if polarization == "s" else (n_arr / cos_j)
        delta = (2.0 * math.pi / wl) * n_arr * d_nm * cos_j
        cos_d = np.cos(delta)
        sin_d = np.sin(delta)

        l00 = cos_d
        l01 = -1j * sin_d / eta_j
        l10 = -1j * eta_j * sin_d
        l11 = cos_d

        nm00 = m00 * l00 + m01 * l10
        nm01 = m00 * l01 + m01 * l11
        nm10 = m10 * l00 + m11 * l10
        nm11 = m10 * l01 + m11 * l11
        m00, m01, m10, m11 = nm00, nm01, nm10, nm11

    denom = eta_0 * m00 + eta_0 * eta_s * m01 + m10 + eta_s * m11
    r_amp = (eta_0 * m00 + eta_0 * eta_s * m01 - m10 - eta_s * m11) / denom
    t_amp = (2.0 * eta_0) / denom

    R = np.real(r_amp * np.conj(r_amp))
    T = (np.real(eta_s) / eta_0.real) * np.real(t_amp * np.conj(t_amp))
    return np.clip(R, 0.0, 1.0), np.clip(T, 0.0, 1.0)


def fit_thin_film_thickness(
    ir: OpticsIR,
    *,
    n_film: float | None = None,
    material: str | None = None,
    cauchy: tuple[float, float, float] | None = None,
    fit_cauchy: bool = False,
    n_substrate: float | str = 1.52,
    n_ambient: float = 1.0,
    thickness_bounds_nm: tuple[float, float] = (50.0, 2000.0),
    angle_deg: float = 0.0,
    polarization: Polarization = "unpolarized",
) -> OpticsIR:
    """Fit single-layer thin-film thickness (with optional Cauchy/Sellmeier dispersion).

    Uses a deterministic coarse grid sweep across ``thickness_bounds_nm`` to avoid local
    Fabry-Perot fringe minima, followed by bounded refinement (and optional joint Cauchy
    ``(d, A, B)`` nonlinear least-squares when ``fit_cauchy=True``).
    """
    sig = require_1d_signal(ir, operation="Thin-film TMM fitting")
    if sig.x_axis.unit == "unknown":
        raise AnalysisNotApplicableError(
            "Thin-film TMM fitting requires a known X-axis unit convertible to nm.",
            hint="Pass --x-unit nm.",
        )

    y_unit = sig.y_axis.unit
    y_arr = np.asarray(sig.y, dtype=np.float64)
    if y_unit == "reflectance_frac":
        mode: Literal["reflectance", "transmittance"] = "reflectance"
        y_meas = y_arr
    elif y_unit == "reflectance_pct":
        mode = "reflectance"
        y_meas = y_arr / 100.0
    elif y_unit == "transmittance_frac":
        mode = "transmittance"
        y_meas = y_arr
    elif y_unit == "transmittance_pct":
        mode = "transmittance"
        y_meas = y_arr / 100.0
    else:
        raise AnalysisNotApplicableError(
            f"Thin-film TMM fitting requires reflectance or transmittance data (got y_unit={y_unit!r}).",
            hint="Provide a reflectance or transmittance spectrum.",
        )

    if sig.point_count < 10:
        raise InsufficientSignalError(
            f"Thin-film TMM fitting requires at least 10 spectral points (got {sig.point_count})."
        )

    d_lo, d_hi = float(thickness_bounds_nm[0]), float(thickness_bounds_nm[1])
    if d_lo <= 0.0 or d_hi <= d_lo:
        raise ValueError("thickness_bounds_nm must satisfy 0 < low < high.")

    x_arr = np.asarray(sig.x, dtype=np.float64)
    wl_nm = (
        x_arr
        if sig.x_axis.unit == "nm"
        else convert_x_values(
            x_arr,
            sig.x_axis.unit,
            "nm",
            is_raman_shift="raman" in sig.x_axis.label.lower(),
            excitation_wavelength_nm=ir.instrument.excitation_wavelength_nm,
        )
    )

    # Resolve substrate index (scalar or built-in material preset)
    if isinstance(n_substrate, str):
        n_sub_arr, _, _ = resolve_material_index(n_substrate, wl_nm)
        n_sub_scalar = float(np.interp(550.0, np.sort(wl_nm), n_sub_arr[np.argsort(wl_nm)]))
    else:
        n_sub_arr = np.full(wl_nm.shape, float(n_substrate), dtype=np.float64)
        n_sub_scalar = float(n_substrate)

    # Resolve film refractive index model
    disp_model: DispersionModel = "constant"
    preset_used: str | None = None
    cauchy_coeffs: tuple[float, float, float] | None = None
    if material is not None:
        n_film_arr, disp_model, cauchy_coeffs = resolve_material_index(material, wl_nm)
        preset_used = material
    elif cauchy is not None:
        disp_model = "cauchy"
        cauchy_coeffs = (float(cauchy[0]), float(cauchy[1]), float(cauchy[2]))
        n_film_arr = cauchy_index(wl_nm, *cauchy_coeffs)
    elif n_film is not None:
        n_film_arr = np.full(wl_nm.shape, float(n_film), dtype=np.float64)
    elif fit_cauchy:
        n_film_arr = np.full(wl_nm.shape, 1.8, dtype=np.float64)
    else:
        raise ValueError("Specify n_film, material preset, or cauchy=(A, B, C) coefficients.")

    def _loss(d_nm: float) -> float:
        r_pred, t_pred = compute_tmm_spectrum(
            wl_nm,
            [(n_film_arr, d_nm)],
            n_ambient=n_ambient,
            n_substrate=n_sub_arr,
            angle_deg=angle_deg,
            polarization=polarization,
        )
        pred = r_pred if mode == "reflectance" else t_pred
        diff = pred - y_meas
        return float(np.mean(diff * diff))

    # Coarse global sweep (~5 nm resolution or 200 grid points minimum) to avoid fringe local minima
    n_grid = max(200, int((d_hi - d_lo) / 5.0))
    grid = np.linspace(d_lo, d_hi, n_grid)
    losses = np.array([_loss(float(d)) for d in grid], dtype=np.float64)
    best_idx = int(np.argmin(losses))
    bracket_lo = float(grid[max(0, best_idx - 2)])
    bracket_hi = float(grid[min(n_grid - 1, best_idx + 2)])

    opt = minimize_scalar(_loss, bounds=(bracket_lo, bracket_hi), method="bounded")
    d_opt = float(opt.x)

    fit_warnings: list[DiagnosticWarning] = []
    if fit_cauchy:
        a0 = cauchy_coeffs[0] if cauchy_coeffs else float(np.mean(n_film_arr))
        b0 = cauchy_coeffs[1] if cauchy_coeffs else 0.01
        c0 = cauchy_coeffs[2] if cauchy_coeffs else 0.0

        def _cauchy_residuals(params: np.ndarray) -> np.ndarray:
            d_v, a_v, b_v = float(params[0]), float(params[1]), float(params[2])
            n_try = cauchy_index(wl_nm, a_v, b_v, c0)
            r_p, t_p = compute_tmm_spectrum(
                wl_nm,
                [(n_try, d_v)],
                n_ambient=n_ambient,
                n_substrate=n_sub_arr,
                angle_deg=angle_deg,
                polarization=polarization,
            )
            return (r_p if mode == "reflectance" else t_p) - y_meas

        lb_c = np.array(
            [d_lo, max(1.0, min(1.05, a0 - 0.05)), min(-0.05, b0 - 0.05)], dtype=np.float64
        )
        ub_c = np.array([d_hi, max(4.5, a0 + 0.5), max(0.25, b0 + 0.1)], dtype=np.float64)
        eps_c = np.minimum(1e-9, 0.01 * (ub_c - lb_c))
        x0_c = np.clip(np.array([d_opt, a0, b0], dtype=np.float64), lb_c + eps_c, ub_c - eps_c)

        res_c = least_squares(
            _cauchy_residuals,
            x0=x0_c,
            bounds=(lb_c, ub_c),
            method="trf",
            max_nfev=2000,
        )
        if np.all(np.isfinite(res_c.x)) and float(res_c.x[0]) > 0.0:
            d_opt = float(res_c.x[0])
            cauchy_coeffs = (float(res_c.x[1]), float(res_c.x[2]), c0)
            disp_model = "cauchy"
            n_film_arr = cauchy_index(wl_nm, *cauchy_coeffs)
            if not res_c.success:
                fit_warnings.append(
                    DiagnosticWarning(
                        code="thin_film_cauchy_not_converged",
                        message=(
                            f"Joint Cauchy refinement did not fully converge ({res_c.message}); "
                            "verify fitted thickness and dispersion coefficients."
                        ),
                    )
                )
        else:
            fit_warnings.append(
                DiagnosticWarning(
                    code="thin_film_cauchy_failed",
                    message=(
                        "Joint Cauchy refinement produced non-finite parameters; "
                        "retained bounded single-parameter thickness fit."
                    ),
                )
            )

    r_opt, t_opt = compute_tmm_spectrum(
        wl_nm,
        [(n_film_arr, d_opt)],
        n_ambient=n_ambient,
        n_substrate=n_sub_arr,
        angle_deg=angle_deg,
        polarization=polarization,
    )
    pred_opt = r_opt if mode == "reflectance" else t_opt
    ss_res = float(np.sum((y_meas - pred_opt) ** 2))
    ss_tot = float(np.sum((y_meas - np.mean(y_meas)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-18 else 0.0
    rmse = math.sqrt(ss_res / y_meas.size)

    order_wl = np.argsort(wl_nm)
    n_film_ref = float(np.interp(550.0, wl_nm[order_wl], n_film_arr[order_wl]))

    metrics = ThinFilmMetrics(
        mode=mode,
        thickness_nm=d_opt,
        refractive_index_film=n_film_ref,
        refractive_index_substrate=n_sub_scalar,
        angle_deg=float(angle_deg),
        rmse=rmse,
        r_squared=r2,
        dispersion_model=disp_model,
        material_preset=preset_used,
        cauchy_a=cauchy_coeffs[0] if cauchy_coeffs else None,
        cauchy_b_um2=cauchy_coeffs[1] if cauchy_coeffs else None,
        cauchy_c_um4=cauchy_coeffs[2] if cauchy_coeffs else None,
    )

    updated = ir.model_copy(deep=True)
    updated.thin_film = metrics
    updated.warnings.extend(fit_warnings)
    updated.provenance.append(
        ProvenanceStep(
            stage="thin_film",
            algorithm="tmm_single_layer_fit",
            params={
                "mode": mode,
                "dispersion_model": disp_model,
                "material_preset": preset_used,
                "n_film_550nm": round(n_film_ref, 4),
                "n_substrate": round(n_sub_scalar, 4),
                "angle_deg": angle_deg,
                "thickness_nm": round(d_opt, 3),
            },
        )
    )
    return updated


__all__ = [
    "OPTICAL_MATERIALS",
    "DispersionModel",
    "Polarization",
    "cauchy_index",
    "compute_tmm_spectrum",
    "fit_thin_film_thickness",
    "resolve_material_index",
    "sellmeier_index",
]
