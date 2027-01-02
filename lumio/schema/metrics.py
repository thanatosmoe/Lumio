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
        description="Coefficient of determination (R^2) over the fitting window.",
    )
    area_fraction: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Fraction of total integrated peak area in multi-peak deconvolution.",
    )
    sigma: float | None = Field(
        default=None,
        gt=0.0,
        description="Gaussian standard deviation parameter (for gaussian/voigt models).",
    )
    gamma: float | None = Field(
        default=None,
        gt=0.0,
        description="Lorentzian HWHM parameter (for lorentzian/voigt models).",
    )
    offset: float | None = Field(
        default=None,
        description="Fitted baseline offset associated with this peak or deconvolution group.",
    )


class DeconvolutionMetrics(BaseModel):
    """Global multi-peak deconvolution fit summary."""

    model_config = ConfigDict(extra="forbid")

    model: Literal["gaussian", "lorentzian", "voigt"] = Field(
        description="Line-shape basis used for global multi-peak deconvolution."
    )
    component_count: int = Field(ge=1, description="Number of simultaneously fitted components.")
    offset: float = Field(description="Shared constant baseline offset c0.")
    x_range: tuple[float, float] = Field(
        description="X-axis fitting domain [x_min, x_max] in active signal units."
    )
    rmse: float = Field(ge=0.0, description="Root-mean-square residual over the fitting domain.")
    r_squared: float = Field(description="Global coefficient of determination (R^2).")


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
    cri_ra: float | None = Field(
        default=None,
        description="CIE 13.3-1995 General Color Rendering Index (Ra, average of R1-R8).",
    )
    cri_r9: float | None = Field(
        default=None,
        description="CIE 13.3-1995 Special Color Rendering Index for saturated red (R9 / TCS09).",
    )
    ler_lm_per_w: float | None = Field(
        default=None,
        ge=0.0,
        description="Luminous Efficacy of Radiation (LER) in lm/W (Km = 683.002 lm/W).",
    )
    excitation_purity: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="CIE 1931 excitation purity pe in [0, 1] relative to white point.",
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


class BeamMetrics(BaseModel):
    """2D elliptical Gaussian laser beam profile fit parameters."""

    model_config = ConfigDict(extra="forbid")

    unit: Literal["px", "um"] = Field(
        default="px",
        description="Spatial unit for centroid, sigma, 1/e^2 diameter, and FWHM.",
    )
    centroid_x: float = Field(description="Fitted beam center X coordinate in ``unit``.")
    centroid_y: float = Field(description="Fitted beam center Y coordinate in ``unit``.")
    sigma_major: float = Field(gt=0.0, description="Major principal-axis standard deviation.")
    sigma_minor: float = Field(gt=0.0, description="Minor principal-axis standard deviation.")
    width_1e2_major: float = Field(
        gt=0.0,
        description="Full 1/e^2 intensity beam diameter along major principal axis (4 * sigma_major).",
    )
    width_1e2_minor: float = Field(
        gt=0.0,
        description="Full 1/e^2 intensity beam diameter along minor principal axis (4 * sigma_minor).",
    )
    fwhm_major: float = Field(gt=0.0, description="FWHM along major principal axis.")
    fwhm_minor: float = Field(gt=0.0, description="FWHM along minor principal axis.")
    ellipticity: float = Field(
        gt=0.0,
        le=1.0,
        description="Beam roundness ratio width_1e2_minor / width_1e2_major in (0, 1].",
    )
    angle_deg: float = Field(
        ge=-90.0,
        le=90.0,
        description="Major principal-axis orientation angle in degrees.",
    )
    peak_intensity: float = Field(description="Fitted Gaussian amplitude above background.")
    background: float = Field(description="Fitted constant background intensity level.")
    r_squared: float = Field(description="Coefficient of determination (R^2) of the 2D fit.")
    pixel_size_um: float | None = Field(
        default=None,
        gt=0.0,
        description="Detector pixel pitch in micrometers, if calibrated.",
    )


class ThinFilmMetrics(BaseModel):
    """Single-layer thin-film Transfer-Matrix Method (TMM) thickness fit metrics."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["reflectance", "transmittance"] = Field(
        description="Optical channel matched against the TMM model."
    )
    thickness_nm: float = Field(gt=0.0, description="Fitted physical film thickness in nm.")
    refractive_index_film: float = Field(
        gt=0.0, description="Real refractive index n of the thin-film layer."
    )
    refractive_index_substrate: float = Field(
        gt=0.0, description="Real refractive index n of the substrate."
    )
    angle_deg: float = Field(
        default=0.0, ge=0.0, lt=90.0, description="Angle of incidence in degrees."
    )
    rmse: float = Field(ge=0.0, description="Root-mean-square residual in fractional [0, 1] units.")
    r_squared: float = Field(description="Coefficient of determination (R^2) of the TMM fit.")
    dispersion_model: Literal["constant", "cauchy", "sellmeier"] = Field(
        default="constant",
        description="Refractive index dispersion model used for the thin-film layer.",
    )
    material_preset: str | None = Field(
        default=None,
        description="Optional built-in optical material preset name (e.g. SiO2, TiO2, Si3N4).",
    )
    cauchy_a: float | None = Field(
        default=None, description="Cauchy A coefficient (dimensionless)."
    )
    cauchy_b_um2: float | None = Field(default=None, description="Cauchy B coefficient in um^2.")
    cauchy_c_um4: float | None = Field(default=None, description="Cauchy C coefficient in um^4.")


__all__ = [
    "BandgapMetrics",
    "BeamMetrics",
    "ColorimetryMetrics",
    "DeconvolutionMetrics",
    "PeakFeature",
    "ThinFilmMetrics",
]
