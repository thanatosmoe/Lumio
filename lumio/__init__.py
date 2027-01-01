"""Lumio — Local-first parsing and deterministic analysis for spectroscopic & optical data."""

from __future__ import annotations

from .api import BatchComparisonResult, ParseResult, compare, convert, inspect, list_readers, parse
from .errors import (
    AnalysisNotApplicableError,
    DependencyMissingError,
    InsufficientSignalError,
    LumioError,
    LumioFileNotFoundError,
    MalformedFileError,
    UnitConversionError,
    UnsupportedFormatError,
)
from .processing import PipelineConfig
from .schema import OpticsIR
from .version import __version__

__all__ = [
    "AnalysisNotApplicableError",
    "BatchComparisonResult",
    "DependencyMissingError",
    "InsufficientSignalError",
    "LumioError",
    "LumioFileNotFoundError",
    "MalformedFileError",
    "OpticsIR",
    "ParseResult",
    "PipelineConfig",
    "UnitConversionError",
    "UnsupportedFormatError",
    "__version__",
    "compare",
    "convert",
    "inspect",
    "list_readers",
    "parse",
]
