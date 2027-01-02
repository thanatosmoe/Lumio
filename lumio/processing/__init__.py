"""Public exports for the Lumio deterministic processing layer."""

from __future__ import annotations

from .baseline import (
    apply_baseline_airpls,
    apply_baseline_als,
    apply_baseline_polynomial,
    compute_airpls_baseline,
    compute_als_baseline,
    compute_polynomial_baseline,
)
from .beam import fit_beam_gaussian_2d
from .colorimetry import compute_colorimetry
from .normalize import NormalizeMethod, apply_normalize
from .peaks import DeconvModel, PeakModel, deconvolve_peaks, detect_and_fit_peaks
from .pipeline import BaselineMethod, PipelineConfig, SmoothMethod, run_pipeline
from .semiconductor import TaucTransition, compute_tauc_bandgap
from .smooth import apply_smooth_gaussian, apply_smooth_savgol
from .thin_film import (
    OPTICAL_MATERIALS,
    DispersionModel,
    Polarization,
    cauchy_index,
    compute_tmm_spectrum,
    fit_thin_film_thickness,
    resolve_material_index,
    sellmeier_index,
)
from .units import (
    C_THZ_NM,
    CM_INV_PER_NM,
    ELEMENTARY_CHARGE_C,
    HC_EV_NM,
    PLANCK_H_J_S,
    SPEED_OF_LIGHT_M_S,
    convert_x_axis,
    convert_x_values,
    convert_y_axis,
    crop_x_range,
)

__all__ = [
    "CM_INV_PER_NM",
    "C_THZ_NM",
    "ELEMENTARY_CHARGE_C",
    "HC_EV_NM",
    "OPTICAL_MATERIALS",
    "PLANCK_H_J_S",
    "SPEED_OF_LIGHT_M_S",
    "BaselineMethod",
    "DeconvModel",
    "DispersionModel",
    "NormalizeMethod",
    "PeakModel",
    "PipelineConfig",
    "Polarization",
    "SmoothMethod",
    "TaucTransition",
    "apply_baseline_airpls",
    "apply_baseline_als",
    "apply_baseline_polynomial",
    "apply_normalize",
    "apply_smooth_gaussian",
    "apply_smooth_savgol",
    "cauchy_index",
    "compute_airpls_baseline",
    "compute_als_baseline",
    "compute_colorimetry",
    "compute_polynomial_baseline",
    "compute_tauc_bandgap",
    "compute_tmm_spectrum",
    "convert_x_axis",
    "convert_x_values",
    "convert_y_axis",
    "crop_x_range",
    "deconvolve_peaks",
    "detect_and_fit_peaks",
    "fit_beam_gaussian_2d",
    "fit_thin_film_thickness",
    "resolve_material_index",
    "run_pipeline",
    "sellmeier_index",
]
