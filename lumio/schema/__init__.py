"""Public exports for the Lumio OpticsIR schema layer."""

from __future__ import annotations

from .ir import (
    AxisSpec,
    DiagnosticWarning,
    InstrumentMetadata,
    OpticsIR,
    ProvenanceStep,
    SignalSeries,
    SourceInfo,
    utc_now_iso,
)
from .metrics import BandgapMetrics, ColorimetryMetrics, PeakFeature
from .units import (
    CANONICAL_X_UNITS,
    CANONICAL_Y_UNITS,
    Modality,
    SpectralXUnit,
    SpectralYUnit,
    normalize_x_unit,
    normalize_y_unit,
)

__all__ = [
    "CANONICAL_X_UNITS",
    "CANONICAL_Y_UNITS",
    "AxisSpec",
    "BandgapMetrics",
    "ColorimetryMetrics",
    "DiagnosticWarning",
    "InstrumentMetadata",
    "Modality",
    "OpticsIR",
    "PeakFeature",
    "ProvenanceStep",
    "SignalSeries",
    "SourceInfo",
    "SpectralXUnit",
    "SpectralYUnit",
    "normalize_x_unit",
    "normalize_y_unit",
    "utc_now_iso",
]
