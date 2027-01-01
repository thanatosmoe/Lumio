"""Structured physical feature and metric models attached to OpticsIR."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PeakFeature(BaseModel):
    """Detected and optionally line-shape-fitted spectral peak."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0, description="Sample index of the detected peak apex.")
    center: float = Field(description="Peak center position in processed x_axis.unit.")
    height: float = Field(description="Peak amplitude above baseline in processed y_axis.unit.")
    prominence: float = Field(ge=0.0, description="Prominence reported by peak detection.")
    fwhm: float | None = Field(
        default=None,
        gt=0.0,
        description="Full Width at Half Maximum in processed x_axis.unit.",
    )
    area: float | None = Field(
        default=None,
        description="Integrated area under the peak in (x_unit * y_unit).",
    )
    model: Literal["none", "gaussian", "lorentzian", "voigt"] = Field(
        default="none",
        description="Analytic line-shape model fitted to this peak.",
    )
    r_squared: float | None = Field(
        default=None,
        description="Coefficient of determination (R^2) over the local fitting window.",
    )


class ColorimetryMetrics(BaseModel):
    """CIE 1931 2-degree colorimetry and correlated color temperature metrics."""

    model_config = ConfigDict(extra="forbid")

    cie_x: float = Field(description="CIE 1931 2-degree chromaticity coordinate x.")
    cie_y: float = Field(description="CIE 1931 2-degree chromaticity coordinate y.")
    cie_u_prime: float = Field(description="CIE 1976 UCS chromaticity coordinate u'.")
    cie_v_prime: float = Field(description="CIE 1976 UCS chromaticity coordinate v'.")
    cct_k: float | None = Field(
        default=None,
        gt=0.0,
        description="Correlated Color Temperature in Kelvin (K).",
    )
    duv: float | None = Field(
        default=None,
        description="Signed distance from the Planckian locus in CIE 1960 UCS (Delta uv).",
    )
    peak_wavelength_nm: float = Field(
        gt=0.0,
        description="Wavelength of maximum emission intensity in nanometers.",
    )
    centroid_wavelength_nm: float = Field(
        gt=0.0,
        description="Intensity-weighted centroid wavelength in nanometers.",
    )
    dominant_wavelength_nm: float | None = Field(
        default=None,
        gt=0.0,
        description="Dominant wavelength referenced to CIE illuminant E/D65 in nanometers.",
    )


class BandgapMetrics(BaseModel):
    """Optical bandgap estimate derived via Tauc plot linear edge extrapolation."""

    model_config = ConfigDict(extra="forbid")

    transition: Literal["direct_allowed", "indirect_allowed"] = Field(
        description="Electronic transition exponent convention used in the Tauc plot."
    )
    eg_ev: float = Field(gt=0.0, description="Extrapolated optical bandgap energy in eV.")
    fit_range_ev: tuple[float, float] = Field(
        description="Photon energy window [E_low, E_high] in eV used for the linear regression."
    )
    r_squared: float = Field(
        description="Coefficient of determination (R^2) of the linear Tauc edge fit."
    )


__all__ = [
    "BandgapMetrics",
    "ColorimetryMetrics",
    "PeakFeature",
]
