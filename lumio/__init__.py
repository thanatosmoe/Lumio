"""Lumio — Local-first parsing and deterministic analysis for spectroscopic & optical data."""

from __future__ import annotations

from .api import ParseResult, convert, inspect, list_readers, parse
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
    "convert",
    "inspect",
    "list_readers",
    "parse",
]
