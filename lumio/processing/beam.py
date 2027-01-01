"""Deterministic 2D rotated elliptical Gaussian laser beam profile fitting."""

from __future__ import annotations

import math

import numpy as np
from scipy.optimize import least_squares

from ..errors import AnalysisNotApplicableError, InsufficientSignalError
from ..schema import BeamMetrics, OpticsIR, ProvenanceStep

_FWHM_FACTOR = 2.0 * math.sqrt(2.0 * math.log(2.0))


def _gaussian_2d_rotated(
    x: np.ndarray,
    y: np.ndarray,
    amp: float,
    x0: float,
    y0: float,
    sx: float,
    sy: float,
    theta: float,
    bg: float,
) -> np.ndarray:
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    dx = x - x0
    dy = y - y0
    xp = dx * cos_t + dy * sin_t
    yp = -dx * sin_t + dy * cos_t
    return bg + amp * np.exp(-0.5 * ((xp / sx) ** 2 + (yp / sy) ** 2))


def fit_beam_gaussian_2d(
    ir: OpticsIR,
    *,
    pixel_size_um: float | None = None,
    max_fit_dim: int = 128,
) -> OpticsIR:
    """Fit a 2D rotated elliptical Gaussian to ``ir.beam_image`` and compute 1/e^2 beam metrics.

    Args:
        ir: Input ``OpticsIR`` with ``modality == "beam_image_2d"``.
        pixel_size_um: Optional detector pixel pitch in micrometers overriding image metadata.
        max_fit_dim: Maximum dimension along either axis used during nonlinear least-squares
            (strided subsampling keeps coordinate scale exact while keeping runtime fast).
    """
    if ir.modality != "beam_image_2d" or ir.beam_image is None:
        raise AnalysisNotApplicableError(
            "2D Gaussian beam fitting requires modality='beam_image_2d' with beam_image data.",
            hint="Load a 2D beam profile image (.png/.tiff) via BeamImageReader.",
        )
    if pixel_size_um is not None and pixel_size_um <= 0.0:
        raise ValueError("pixel_size_um must be > 0 when provided.")

    img = np.asarray(ir.beam_image.pixels, dtype=np.float64)
    h, w = img.shape
    if h < 5 or w < 5:
        raise InsufficientSignalError(
            f"2D beam fitting requires at least a 5x5 image (got {w}x{h})."
        )

    dynamic_range = float(np.max(img) - np.min(img))
    if dynamic_range <= 1e-12:
        raise InsufficientSignalError("Beam image is flat (zero dynamic range); cannot fit beam.")

    # Robust initial parameter estimation from border background + second central moments
    border = np.concatenate([img[0, :], img[-1, :], img[:, 0], img[:, -1]])
    bg0 = float(np.median(border))
    sub = np.clip(img - bg0, 0.0, None)
    amp0 = float(np.max(sub))
    if amp0 <= 1e-12:
        bg0 = float(np.min(img))
        sub = img - bg0
        amp0 = float(np.max(sub))

    # Threshold at 20% of peak for clean moment estimation unaffected by outer noise
    mask = sub >= 0.2 * amp0
    yy_full, xx_full = np.mgrid[0:h, 0:w].astype(np.float64)
    weights = np.where(mask, sub, 0.0)
    w_sum = float(np.sum(weights))
    if w_sum <= 0.0:
        peak_y, peak_x = np.unravel_index(int(np.argmax(sub)), img.shape)
        x0_init, y0_init = float(peak_x), float(peak_y)
        sx0, sy0, theta0 = max(w / 8.0, 1.5), max(h / 8.0, 1.5), 0.0
    else:
        x0_init = float(np.sum(weights * xx_full) / w_sum)
        y0_init = float(np.sum(weights * yy_full) / w_sum)
        dx = xx_full - x0_init
        dy = yy_full - y0_init
        m_xx = float(np.sum(weights * dx * dx) / w_sum)
        m_yy = float(np.sum(weights * dy * dy) / w_sum)
        m_xy = float(np.sum(weights * dx * dy) / w_sum)
        # Eigenvalues of 2x2 covariance give initial principal variances (scaled up slightly for 20% clip)
        trace = m_xx + m_yy
        det_term = math.sqrt(max(0.0, (m_xx - m_yy) ** 2 + 4.0 * m_xy * m_xy))
        lam1 = max(0.5 * (trace + det_term), 0.5)
        lam2 = max(0.5 * (trace - det_term), 0.5)
        sx0 = max(math.sqrt(lam1) * 1.15, 0.8)
        sy0 = max(math.sqrt(lam2) * 1.15, 0.8)
        theta0 = 0.5 * math.atan2(2.0 * m_xy, m_xx - m_yy)

    # Strided subsampling for large camera frames while keeping exact full-image pixel coordinates
    step_y = max(1, h // max_fit_dim)
    step_x = max(1, w // max_fit_dim)
    xs = xx_full[::step_y, ::step_x].ravel()
    ys = yy_full[::step_y, ::step_x].ravel()
    zs = img[::step_y, ::step_x].ravel()

    p0 = np.array([amp0, x0_init, y0_init, sx0, sy0, theta0, bg0], dtype=np.float64)
    lower = np.array([0.0, 0.0, 0.0, 0.3, 0.3, -math.pi, -np.inf], dtype=np.float64)
    upper = np.array(
        [
            dynamic_range * 5.0 + 1e-6,
            float(w - 1),
            float(h - 1),
            float(w) * 2.0,
            float(h) * 2.0,
            math.pi,
            np.inf,
        ],
        dtype=np.float64,
    )
    p0 = np.clip(p0, lower + 1e-9, upper - 1e-9)

    def _residuals(params: np.ndarray) -> np.ndarray:
        pred = _gaussian_2d_rotated(
            xs, ys, params[0], params[1], params[2], params[3], params[4], params[5], params[6]
        )
        return pred - zs

    result = least_squares(_residuals, p0, bounds=(lower, upper), method="trf", max_nfev=1500)
    if not result.success or not np.all(np.isfinite(result.x)):
        raise InsufficientSignalError(
            f"2D Gaussian beam fit failed to converge ({result.message})."
        )

    amp, x0, y0, sx, sy, theta, bg = (float(v) for v in result.x)

    # Compute R^2 on full image
    pred_full = _gaussian_2d_rotated(xx_full, yy_full, amp, x0, y0, sx, sy, theta, bg)
    ss_res = float(np.sum((img - pred_full) ** 2))
    ss_tot = float(np.sum((img - np.mean(img)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-18 else 0.0

    # Canonicalize major >= minor principal axis and fold angle into [-90, 90] deg
    if sy > sx:
        sigma_major, sigma_minor = sy, sx
        theta = theta + math.pi / 2.0
    else:
        sigma_major, sigma_minor = sx, sy

    angle_deg = math.degrees(theta)
    while angle_deg > 90.0:
        angle_deg -= 180.0
    while angle_deg <= -90.0:
        angle_deg += 180.0

    pitch = pixel_size_um if pixel_size_um is not None else ir.beam_image.pixel_size_um
    scale = pitch if pitch is not None else 1.0
    unit = "um" if pitch is not None else "px"

    smaj = sigma_major * scale
    smin = sigma_minor * scale
    metrics = BeamMetrics(
        unit=unit,
        centroid_x=x0 * scale,
        centroid_y=y0 * scale,
        sigma_major=smaj,
        sigma_minor=smin,
        width_1e2_major=4.0 * smaj,
        width_1e2_minor=4.0 * smin,
        fwhm_major=_FWHM_FACTOR * smaj,
        fwhm_minor=_FWHM_FACTOR * smin,
        ellipticity=min(1.0, smin / smaj),
        angle_deg=angle_deg,
        peak_intensity=amp,
        background=bg,
        r_squared=r2,
        pixel_size_um=pitch,
    )

    updated = ir.model_copy(deep=True)
    updated.beam = metrics
    updated.provenance.append(
        ProvenanceStep(
            stage="beam",
            algorithm="gaussian_2d_rotated",
            params={
                "pixel_size_um": pitch,
                "unit": unit,
                "r_squared": round(r2, 6),
            },
        )
    )
    return updated


__all__ = ["fit_beam_gaussian_2d"]
