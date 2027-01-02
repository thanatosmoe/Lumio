"""Core OpticsIR v1.0 intermediate representation data contract."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..version import __version__
from .metrics import (
    BandgapMetrics,
    BeamMetrics,
    ColorimetryMetrics,
    DeconvolutionMetrics,
    PeakFeature,
    ThinFilmMetrics,
)
from .units import Modality


def utc_now_iso() -> str:
    """Return a timezone-aware UTC ISO-8601 timestamp string."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class AxisSpec(BaseModel):
    """Explicit physical axis metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1, description="Human-readable physical axis label.")
    unit: str = Field(min_length=1, description="Canonical unit literal or 'unknown'.")
    original_label: str | None = Field(
        default=None,
        description="Verbatim raw axis label/header extracted from the source instrument file.",
    )


class InstrumentMetadata(BaseModel):
    """Hardware and acquisition parameters extracted from an instrument file."""

    model_config = ConfigDict(extra="forbid")

    vendor: str | None = None
    model: str | None = None
    serial_number: str | None = None
    integration_time_ms: float | None = Field(default=None, gt=0.0)
    averages: int | None = Field(default=None, ge=1)
    boxcar_width: int | None = Field(default=None, ge=0)
    excitation_wavelength_nm: float | None = Field(default=None, gt=0.0)
    acquired_at: str | None = None
    extra: dict[str, str | int | float | bool] = Field(default_factory=dict)


class SourceInfo(BaseModel):
    """Provenance metadata identifying the original input file and reader."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file_name: str = Field(min_length=1)
    reader: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    bytes: int = Field(ge=0)


class ProvenanceStep(BaseModel):
    """Audit log entry recording one deterministic ingestion or processing stage."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: str = Field(min_length=1)
    algorithm: str = Field(min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    applied_at: str = Field(default_factory=utc_now_iso)


class DiagnosticWarning(BaseModel):
    """Structured non-fatal warning emitted during parsing or physical analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class SignalSeries(BaseModel):
    """Immutable 1D spectral trace with validated finite equal-length x/y arrays."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    x_axis: AxisSpec
    y_axis: AxisSpec
    x: tuple[float, ...]
    y: tuple[float, ...]

    @model_validator(mode="after")
    def _validate_arrays(self) -> SignalSeries:
        if len(self.x) == 0:
            raise ValueError("SignalSeries arrays must contain at least one data point.")
        if len(self.x) != len(self.y):
            raise ValueError(
                f"SignalSeries x and y must have equal length (got {len(self.x)} and {len(self.y)})."
            )
        if not all(math.isfinite(v) for v in self.x):
            raise ValueError("SignalSeries x contains non-finite (NaN or Inf) values.")
        if not all(math.isfinite(v) for v in self.y):
            raise ValueError("SignalSeries y contains non-finite (NaN or Inf) values.")
        return self

    @property
    def point_count(self) -> int:
        return len(self.x)

    @property
    def x_min(self) -> float:
        return min(self.x)

    @property
    def x_max(self) -> float:
        return max(self.x)

    @property
    def y_min(self) -> float:
        return min(self.y)

    @property
    def y_max(self) -> float:
        return max(self.y)

    @property
    def is_monotonic_increasing(self) -> bool:
        return all(self.x[i] <= self.x[i + 1] for i in range(len(self.x) - 1))

    @property
    def is_monotonic_decreasing(self) -> bool:
        return all(self.x[i] >= self.x[i + 1] for i in range(len(self.x) - 1))

    @property
    def is_monotonic(self) -> bool:
        return self.is_monotonic_increasing or self.is_monotonic_decreasing

    def summary_dict(self) -> dict[str, Any]:
        """Return a bounded summary dictionary omitting raw float arrays."""
        return {
            "x_axis": self.x_axis.model_dump(mode="json"),
            "y_axis": self.y_axis.model_dump(mode="json"),
            "point_count": self.point_count,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "is_monotonic": self.is_monotonic,
        }


class BeamImageData(BaseModel):
    """Immutable 2D laser beam intensity map with validated dimensions and finite pixels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    width: int = Field(ge=2)
    height: int = Field(ge=2)
    pixel_size_um: float | None = Field(default=None, gt=0.0)
    intensity_unit: str = Field(default="counts", min_length=1)
    pixels: tuple[tuple[float, ...], ...]

    @model_validator(mode="after")
    def _validate_matrix(self) -> BeamImageData:
        if len(self.pixels) != self.height:
            raise ValueError(
                f"BeamImageData pixel rows ({len(self.pixels)}) must equal height ({self.height})."
            )
        for row_idx, row in enumerate(self.pixels):
            if len(row) != self.width:
                raise ValueError(
                    f"BeamImageData row {row_idx} length ({len(row)}) must equal width ({self.width})."
                )
            if not all(math.isfinite(v) for v in row):
                raise ValueError(f"BeamImageData row {row_idx} contains non-finite values.")
        return self

    @property
    def min_val(self) -> float:
        return min(min(r) for r in self.pixels)

    @property
    def max_val(self) -> float:
        return max(max(r) for r in self.pixels)

    @property
    def mean_val(self) -> float:
        total = sum(sum(r) for r in self.pixels)
        return total / (self.width * self.height)

    def summary_dict(self) -> dict[str, Any]:
        """Return a bounded summary dictionary omitting raw 2D pixel matrices."""
        return {
            "width": self.width,
            "height": self.height,
            "pixel_size_um": self.pixel_size_um,
            "intensity_unit": self.intensity_unit,
            "min_val": self.min_val,
            "max_val": self.max_val,
            "mean_val": self.mean_val,
        }


class OpticsIR(BaseModel):
    """Single source of truth intermediate representation for optical measurement data."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    producer_version: str = Field(default=__version__)
    modality: Modality = "spectrum_1d"
    source: SourceInfo
    instrument: InstrumentMetadata = Field(default_factory=InstrumentMetadata)
    raw: SignalSeries | None = None
    beam_image: BeamImageData | None = None
    processed: SignalSeries | None = None
    baseline: tuple[float, ...] | None = None
    peaks: list[PeakFeature] = Field(default_factory=list)
    deconvolution: DeconvolutionMetrics | None = None
    colorimetry: ColorimetryMetrics | None = None
    bandgap: BandgapMetrics | None = None
    beam: BeamMetrics | None = None
    thin_film: ThinFilmMetrics | None = None
    warnings: list[DiagnosticWarning] = Field(default_factory=list)
    provenance: list[ProvenanceStep] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_modality_payload(self) -> OpticsIR:
        if self.modality == "beam_image_2d":
            if self.beam_image is None:
                raise ValueError("OpticsIR with modality='beam_image_2d' requires beam_image.")
        else:
            if self.raw is None:
                raise ValueError(
                    f"OpticsIR with modality={self.modality!r} requires raw SignalSeries."
                )

        if self.baseline is not None:
            target = self.processed if self.processed is not None else self.raw
            if target is None:
                raise ValueError("baseline cannot be set without a 1D signal.")
            if len(self.baseline) != len(target.x):
                raise ValueError(
                    f"baseline length ({len(self.baseline)}) must match active signal length ({len(target.x)})."
                )
            if not all(math.isfinite(v) for v in self.baseline):
                raise ValueError("baseline contains non-finite (NaN or Inf) values.")
        return self

    @property
    def active_signal(self) -> SignalSeries:
        """Return ``processed`` if present, otherwise ``raw`` (for 1D spectral modalities)."""
        sig = self.processed if self.processed is not None else self.raw
        if sig is None:
            raise ValueError("active_signal is only available for 1D spectral modalities.")
        return sig

    def to_summary_dict(self) -> dict[str, Any]:
        """Serialize OpticsIR into a bounded AI-safe summary omitting raw numeric arrays."""
        return {
            "schema_version": self.schema_version,
            "producer_version": self.producer_version,
            "modality": self.modality,
            "source": self.source.model_dump(mode="json"),
            "instrument": self.instrument.model_dump(mode="json"),
            "raw": self.raw.summary_dict() if self.raw is not None else None,
            "beam_image": self.beam_image.summary_dict() if self.beam_image is not None else None,
            "processed": self.processed.summary_dict() if self.processed is not None else None,
            "has_baseline": self.baseline is not None,
            "peaks": [p.model_dump(mode="json") for p in self.peaks],
            "deconvolution": self.deconvolution.model_dump(mode="json")
            if self.deconvolution is not None
            else None,
            "colorimetry": self.colorimetry.model_dump(mode="json")
            if self.colorimetry is not None
            else None,
            "bandgap": self.bandgap.model_dump(mode="json") if self.bandgap is not None else None,
            "beam": self.beam.model_dump(mode="json") if self.beam is not None else None,
            "thin_film": self.thin_film.model_dump(mode="json")
            if self.thin_film is not None
            else None,
            "warnings": [w.model_dump(mode="json") for w in self.warnings],
            "provenance": [s.model_dump(mode="json") for s in self.provenance],
        }


__all__ = [
    "AxisSpec",
    "BeamImageData",
    "DiagnosticWarning",
    "InstrumentMetadata",
    "OpticsIR",
    "ProvenanceStep",
    "SignalSeries",
    "SourceInfo",
    "utc_now_iso",
]
