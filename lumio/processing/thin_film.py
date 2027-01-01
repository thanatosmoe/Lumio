"""Exact Fresnel Transfer-Matrix Method (TMM) solver and thin-film thickness fitting."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

import numpy as np
from scipy.optimize import minimize_scalar

from ..errors import AnalysisNotApplicableError, InsufficientSignalError
from ..schema import OpticsIR, ProvenanceStep, ThinFilmMetrics
from .units import convert_x_values

Polarization = Literal["s", "p", "unpolarized"]


def _cos_theta_branch(n_inc: float, sin_theta_inc: float, n_layer: complex) -> complex:
    val = np.sqrt(1.0 - (n_inc * sin_theta_inc / n_layer) ** 2 + 0j)
    # Enforce physically decaying branch Im(n * cos(theta)) >= 0
    if (n_layer * val).imag < 0.0:
        val = -val
    return complex(val)


def compute_tmm_spectrum(
    wavelengths_nm: np.ndarray,
    layers: Sequence[tuple[complex | float, float]],
    *,
    n_ambient: float = 1.0,
    n_substrate: complex | float = 1.52,
    angle_deg: float = 0.0,
    polarization: Polarization = "unpolarized",
) -> tuple[np.ndarray, np.ndarray]:
    """Compute exact reflectance R(lambda) and transmittance T(lambda) via 2x2 Transfer-Matrix Method.

    Args:
        wavelengths_nm: 1D array of positive vacuum wavelengths in nanometers.
        layers: Ordered sequence of ``(n_complex, thickness_nm)`` from incident medium toward substrate.
        n_ambient: Real refractive index of the incident half-space (default 1.0 air).
        n_substrate: Refractive index of the exit substrate half-space.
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
    n_sub_c = complex(n_substrate)
    cos_s = _cos_theta_branch(n_ambient, sin_0, n_sub_c)

    if polarization == "s":
        eta_0 = complex(n_ambient * cos_0)
        eta_s = n_sub_c * cos_s
    else:
        eta_0 = complex(n_ambient / cos_0)
        eta_s = n_sub_c / cos_s

    # Vectorized 2x2 characteristic matrix accumulation over wavelengths
    m00 = np.ones(wl.size, dtype=np.complex128)
    m01 = np.zeros(wl.size, dtype=np.complex128)
    m10 = np.zeros(wl.size, dtype=np.complex128)
    m11 = np.ones(wl.size, dtype=np.complex128)

    for n_val, d_nm in layers:
        if d_nm < 0.0:
            raise ValueError("Layer thickness_nm must be >= 0.")
        n_c = complex(n_val)
        cos_j = _cos_theta_branch(n_ambient, sin_0, n_c)
        eta_j = (n_c * cos_j) if polarization == "s" else (n_c / cos_j)
        delta = (2.0 * math.pi / wl) * n_c * d_nm * cos_j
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
    T = (eta_s.real / eta_0.real) * np.real(t_amp * np.conj(t_amp))
    return np.clip(R, 0.0, 1.0), np.clip(T, 0.0, 1.0)


def fit_thin_film_thickness(
    ir: OpticsIR,
    *,
    n_film: float,
    n_substrate: float = 1.52,
    n_ambient: float = 1.0,
    thickness_bounds_nm: tuple[float, float] = (50.0, 2000.0),
    angle_deg: float = 0.0,
    polarization: Polarization = "unpolarized",
) -> OpticsIR:
    """Fit single-layer dielectric thin-film thickness from measured reflectance or transmittance.

    Uses a deterministic coarse grid sweep across ``thickness_bounds_nm`` to avoid local
    Fabry-Perot fringe minima, followed by bounded Brent refinement.
    """
    if ir.modality == "beam_image_2d":
        raise AnalysisNotApplicableError(
            "Thin-film TMM fitting requires a 1D spectral measurement."
        )
    sig = ir.active_signal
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

    def _loss(d_nm: float) -> float:
        r_pred, t_pred = compute_tmm_spectrum(
            wl_nm,
            [(n_film, d_nm)],
            n_ambient=n_ambient,
            n_substrate=n_substrate,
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
    r_opt, t_opt = compute_tmm_spectrum(
        wl_nm,
        [(n_film, d_opt)],
        n_ambient=n_ambient,
        n_substrate=n_substrate,
        angle_deg=angle_deg,
        polarization=polarization,
    )
    pred_opt = r_opt if mode == "reflectance" else t_opt
    ss_res = float(np.sum((y_meas - pred_opt) ** 2))
    ss_tot = float(np.sum((y_meas - np.mean(y_meas)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-18 else 0.0
    rmse = math.sqrt(ss_res / y_meas.size)

    metrics = ThinFilmMetrics(
        mode=mode,
        thickness_nm=d_opt,
        refractive_index_film=float(n_film),
        refractive_index_substrate=float(n_substrate),
        angle_deg=float(angle_deg),
        rmse=rmse,
        r_squared=r2,
    )

    updated = ir.model_copy(deep=True)
    updated.thin_film = metrics
    updated.provenance.append(
        ProvenanceStep(
            stage="thin_film",
            algorithm="tmm_single_layer_fit",
            params={
                "mode": mode,
                "n_film": n_film,
                "n_substrate": n_substrate,
                "angle_deg": angle_deg,
                "thickness_nm": round(d_opt, 3),
            },
        )
    )
    return updated


__all__ = [
    "Polarization",
    "compute_tmm_spectrum",
    "fit_thin_film_thickness",
]
