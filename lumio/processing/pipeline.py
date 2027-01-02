"""Composable deterministic processing pipeline for OpticsIR."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..schema import OpticsIR
from .baseline import apply_baseline_airpls, apply_baseline_als, apply_baseline_polynomial
from .beam import fit_beam_gaussian_2d
from .colorimetry import compute_colorimetry
from .normalize import NormalizeMethod, apply_normalize
from .peaks import DeconvModel, PeakModel, deconvolve_peaks, detect_and_fit_peaks
from .semiconductor import TaucTransition, compute_tauc_bandgap
from .smooth import apply_smooth_gaussian, apply_smooth_savgol
from .thin_film import Polarization, fit_thin_film_thickness
from .units import convert_x_axis, convert_y_axis, crop_x_range

BaselineMethod = Literal["none", "als", "airpls", "poly"]
SmoothMethod = Literal["none", "savgol", "gaussian"]


class PipelineConfig(BaseModel):
    """Declarative configuration for running a deterministic Lumio processing pipeline."""

    model_config = ConfigDict(extra="forbid")

    target_x_unit: str | None = None
    target_y_unit: str | None = None
    x_range: tuple[float, float] | None = None

    baseline: BaselineMethod = "none"
    baseline_lam: float = Field(default=1e5, gt=0.0)
    baseline_p: float = Field(default=0.01, gt=0.0, lt=1.0)
    baseline_degree: int = Field(default=3, ge=0, le=10)

    smooth: SmoothMethod = "none"
    smooth_window: int = Field(default=11, ge=3)
    smooth_polyorder: int = Field(default=3, ge=0)
    smooth_sigma: float = Field(default=2.0, gt=0.0)

    normalize: NormalizeMethod = "none"

    find_peaks: bool = False
    peak_model: PeakModel = "gaussian"
    peak_prominence: float | None = Field(default=None, gt=0.0)
    peak_distance: int | None = Field(default=None, ge=1)
    max_peaks: int = Field(default=20, ge=1, le=200)

    deconvolve: bool = False
    deconv_model: DeconvModel = "gaussian"
    deconv_centers: tuple[float, ...] | None = None
    deconv_n_peaks: int | None = Field(default=None, ge=1, le=12)
    deconv_max_peaks: int = Field(default=6, ge=1, le=12)

    colorimetry: bool = False

    bandgap: TaucTransition | None = None
    bandgap_thickness_cm: float | None = Field(default=None, gt=0.0)
    bandgap_window_ev: tuple[float, float] | None = None

    fit_beam: bool = False
    pixel_size_um: float | None = Field(default=None, gt=0.0)

    thin_film_n: float | None = Field(default=None, gt=0.0)
    thin_film_material: str | None = None
    thin_film_cauchy: tuple[float, float, float] | None = None
    thin_film_fit_cauchy: bool = False
    thin_film_n_substrate: float | str = 1.52
    thin_film_bounds_nm: tuple[float, float] = (50.0, 2000.0)
    thin_film_angle_deg: float = Field(default=0.0, ge=0.0, lt=90.0)
    thin_film_polarization: Polarization = "unpolarized"


def run_pipeline(ir: OpticsIR, config: PipelineConfig) -> OpticsIR:
    """Execute configured processing stages in deterministic order without mutating ``ir``."""
    current = ir.model_copy(deep=True)

    if config.fit_beam:
        current = fit_beam_gaussian_2d(current, pixel_size_um=config.pixel_size_um)
        return current

    if config.target_x_unit:
        current = convert_x_axis(current, config.target_x_unit)

    if config.target_y_unit:
        current = convert_y_axis(current, config.target_y_unit)

    if config.x_range is not None:
        current = crop_x_range(current, config.x_range[0], config.x_range[1])

    if config.baseline == "als":
        current = apply_baseline_als(current, lam=config.baseline_lam, p=config.baseline_p)
    elif config.baseline == "airpls":
        current = apply_baseline_airpls(current, lam=config.baseline_lam)
    elif config.baseline == "poly":
        current = apply_baseline_polynomial(current, degree=config.baseline_degree)

    if config.smooth == "savgol":
        current = apply_smooth_savgol(
            current,
            window_length=config.smooth_window,
            polyorder=config.smooth_polyorder,
        )
    elif config.smooth == "gaussian":
        current = apply_smooth_gaussian(current, sigma=config.smooth_sigma)

    if config.normalize != "none":
        current = apply_normalize(current, method=config.normalize)

    if config.deconvolve:
        current = deconvolve_peaks(
            current,
            model=config.deconv_model,
            centers=config.deconv_centers,
            n_peaks=config.deconv_n_peaks,
            prominence=config.peak_prominence,
            max_peaks=config.deconv_max_peaks,
        )
    elif config.find_peaks:
        current = detect_and_fit_peaks(
            current,
            model=config.peak_model,
            prominence=config.peak_prominence,
            distance=config.peak_distance,
            max_peaks=config.max_peaks,
        )

    if config.colorimetry:
        current = compute_colorimetry(current)

    if config.bandgap is not None:
        current = compute_tauc_bandgap(
            current,
            transition=config.bandgap,
            thickness_cm=config.bandgap_thickness_cm,
            fit_window_ev=config.bandgap_window_ev,
        )

    if (
        config.thin_film_n is not None
        or config.thin_film_material is not None
        or config.thin_film_cauchy is not None
        or config.thin_film_fit_cauchy
    ):
        current = fit_thin_film_thickness(
            current,
            n_film=config.thin_film_n,
            material=config.thin_film_material,
            cauchy=config.thin_film_cauchy,
            fit_cauchy=config.thin_film_fit_cauchy,
            n_substrate=config.thin_film_n_substrate,
            thickness_bounds_nm=config.thin_film_bounds_nm,
            angle_deg=config.thin_film_angle_deg,
            polarization=config.thin_film_polarization,
        )

    return current


__all__ = [
    "BaselineMethod",
    "PipelineConfig",
    "SmoothMethod",
    "run_pipeline",
]
