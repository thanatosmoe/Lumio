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
from .colorimetry import compute_colorimetry
from .peaks import PeakModel, detect_and_fit_peaks
from .pipeline import BaselineMethod, PipelineConfig, SmoothMethod, run_pipeline
from .semiconductor import TaucTransition, compute_tauc_bandgap
from .smooth import apply_smooth_gaussian, apply_smooth_savgol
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
)

__all__ = [
    "CM_INV_PER_NM",
    "C_THZ_NM",
    "ELEMENTARY_CHARGE_C",
    "HC_EV_NM",
    "PLANCK_H_J_S",
    "SPEED_OF_LIGHT_M_S",
    "BaselineMethod",
    "PeakModel",
    "PipelineConfig",
    "SmoothMethod",
    "TaucTransition",
    "apply_baseline_airpls",
    "apply_baseline_als",
    "apply_baseline_polynomial",
    "apply_smooth_gaussian",
    "apply_smooth_savgol",
    "compute_airpls_baseline",
    "compute_als_baseline",
    "compute_colorimetry",
    "compute_polynomial_baseline",
    "compute_tauc_bandgap",
    "convert_x_axis",
    "convert_x_values",
    "convert_y_axis",
    "detect_and_fit_peaks",
    "run_pipeline",
]
