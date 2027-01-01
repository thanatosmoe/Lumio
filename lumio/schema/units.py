"""Canonical physical unit literals and conservative unit-string normalization."""

from __future__ import annotations

import re
from typing import Literal

SpectralXUnit = Literal["nm", "um", "cm-1", "eV", "THz", "unknown"]

SpectralYUnit = Literal[
    "counts",
    "intensity_au",
    "transmittance_frac",
    "transmittance_pct",
    "reflectance_frac",
    "reflectance_pct",
    "absorbance",
    "irradiance",
    "unknown",
]

Modality = Literal[
    "spectrum_1d",
    "spectrum_series",
    "beam_image_2d",
]

CANONICAL_X_UNITS: frozenset[str] = frozenset({"nm", "um", "cm-1", "eV", "THz", "unknown"})
CANONICAL_Y_UNITS: frozenset[str] = frozenset(
    {
        "counts",
        "intensity_au",
        "transmittance_frac",
        "transmittance_pct",
        "reflectance_frac",
        "reflectance_pct",
        "absorbance",
        "irradiance",
        "unknown",
    }
)

_X_UNIT_ALIASES: dict[str, SpectralXUnit] = {
    "nm": "nm",
    "nanometer": "nm",
    "nanometers": "nm",
    "nanometre": "nm",
    "nanometres": "nm",
    "um": "um",
    "µm": "um",
    "μm": "um",
    "micron": "um",
    "microns": "um",
    "micrometer": "um",
    "micrometers": "um",
    "micrometre": "um",
    "micrometres": "um",
    "cm-1": "cm-1",
    "cm^-1": "cm-1",
    "cm⁻¹": "cm-1",
    "1/cm": "cm-1",
    "wavenumber": "cm-1",
    "wavenumbers": "cm-1",
    "raman shift": "cm-1",
    "raman shift (cm-1)": "cm-1",
    "raman shift (cm^-1)": "cm-1",
    "ev": "eV",
    "electronvolt": "eV",
    "electronvolts": "eV",
    "electron-volt": "eV",
    "thz": "THz",
    "terahertz": "THz",
}

_Y_UNIT_ALIASES: dict[str, SpectralYUnit] = {
    "counts": "counts",
    "count": "counts",
    "cts": "counts",
    "cps": "counts",
    "intensity": "intensity_au",
    "a.u.": "intensity_au",
    "au": "intensity_au",
    "arb": "intensity_au",
    "arb. u.": "intensity_au",
    "arb. units": "intensity_au",
    "arbitrary units": "intensity_au",
    "intensity_au": "intensity_au",
    "relative intensity": "intensity_au",
    "%t": "transmittance_pct",
    "t%": "transmittance_pct",
    "% transmittance": "transmittance_pct",
    "transmittance (%)": "transmittance_pct",
    "transmittance_pct": "transmittance_pct",
    "percent transmittance": "transmittance_pct",
    "transmittance": "transmittance_frac",
    "transmittance_frac": "transmittance_frac",
    "%r": "reflectance_pct",
    "r%": "reflectance_pct",
    "% reflectance": "reflectance_pct",
    "reflectance (%)": "reflectance_pct",
    "reflectance_pct": "reflectance_pct",
    "percent reflectance": "reflectance_pct",
    "reflectance": "reflectance_frac",
    "reflectance_frac": "reflectance_frac",
    "abs": "absorbance",
    "abs.": "absorbance",
    "absorbance": "absorbance",
    "absorbance units": "absorbance",
    "od": "absorbance",
    "optical density": "absorbance",
    "irradiance": "irradiance",
    "uw/cm2/nm": "irradiance",
    "uw/(cm^2*nm)": "irradiance",
    "w/m2/nm": "irradiance",
    "spectral irradiance": "irradiance",
}

_BRACKET_RE = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")


def _clean_token(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip()).lower()


def normalize_x_unit(raw_unit: str | None) -> SpectralXUnit:
    """Conservatively normalize a raw X-axis unit or header string.

    Returns ``"unknown"`` if no canonical physical unit can be reliably identified.
    Never guesses nanometers when units are absent.
    """
    if not raw_unit:
        return "unknown"
    cleaned = _clean_token(raw_unit)
    if cleaned in _X_UNIT_ALIASES:
        return _X_UNIT_ALIASES[cleaned]

    # Check parenthesized or bracketed unit tokens, e.g. "Wavelength (nm)"
    for match in _BRACKET_RE.findall(raw_unit):
        token = _clean_token(match)
        if token in _X_UNIT_ALIASES:
            return _X_UNIT_ALIASES[token]

    # Check unambiguous suffix/substring patterns separated by whitespace or punctuation
    for key, canonical in (
        ("cm^-1", "cm-1"),
        ("cm-1", "cm-1"),
        ("cm⁻¹", "cm-1"),
        ("1/cm", "cm-1"),
        ("wavenumber", "cm-1"),
        ("nanometer", "nm"),
        ("nanometre", "nm"),
        ("micrometer", "um"),
        ("micrometre", "um"),
        ("micron", "um"),
        ("µm", "um"),
        ("μm", "um"),
        ("terahertz", "THz"),
    ):
        if key in cleaned:
            return canonical

    # Check standalone short unit tokens (e.g., "wavelength nm", "energy ev")
    tokens = re.split(r"[\s,;/:\(\)\[\]]+", cleaned)
    for tok in reversed(tokens):
        if tok in ("nm", "um", "ev", "thz"):
            return _X_UNIT_ALIASES[tok]

    return "unknown"


def normalize_y_unit(raw_unit: str | None) -> SpectralYUnit:
    """Conservatively normalize a raw Y-axis unit or header string.

    Returns ``"unknown"`` if no canonical unit can be reliably identified.
    """
    if not raw_unit:
        return "unknown"
    cleaned = _clean_token(raw_unit)
    if cleaned in _Y_UNIT_ALIASES:
        return _Y_UNIT_ALIASES[cleaned]

    # Distinguish percentage transmittance/reflectance before generic matches
    has_pct = "%" in cleaned or "percent" in cleaned
    if "transmittance" in cleaned or cleaned.endswith("t%") or "%t" in cleaned:
        return "transmittance_pct" if has_pct else "transmittance_frac"
    if "reflectance" in cleaned or cleaned.endswith("r%") or "%r" in cleaned:
        return "reflectance_pct" if has_pct else "reflectance_frac"
    if "absorbance" in cleaned or "optical density" in cleaned:
        return "absorbance"
    if "irradiance" in cleaned or "w/cm" in cleaned or "w/m" in cleaned:
        return "irradiance"

    for match in _BRACKET_RE.findall(raw_unit):
        token = _clean_token(match)
        if token in _Y_UNIT_ALIASES:
            return _Y_UNIT_ALIASES[token]

    if "count" in cleaned or "cps" in cleaned:
        return "counts"
    if "intensity" in cleaned or "a.u." in cleaned or "arb" in cleaned:
        return "intensity_au"

    return "unknown"


__all__ = [
    "CANONICAL_X_UNITS",
    "CANONICAL_Y_UNITS",
    "Modality",
    "SpectralXUnit",
    "SpectralYUnit",
    "normalize_x_unit",
    "normalize_y_unit",
]
