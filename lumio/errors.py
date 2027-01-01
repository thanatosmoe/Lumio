"""Typed error hierarchy and stable machine-readable error codes for Lumio."""

from __future__ import annotations


class LumioError(Exception):
    """Base exception for all predictable domain and validation errors in Lumio.

    Attributes:
        code: Stable snake_case machine-readable error identifier.
        message: Concise human-readable description of what went wrong.
        hint: Optional actionable suggestion for resolving the error.
    """

    default_code: str = "lumio_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        hint: str | None = None,
    ) -> None:
        self.code = code or self.default_code
        self.message = message
        self.hint = hint
        full_msg = f"[{self.code}] {self.message}"
        if self.hint:
            full_msg = f"{full_msg} (Hint: {self.hint})"
        super().__init__(full_msg)


class LumioFileNotFoundError(LumioError):
    """Raised when an input file path does not exist or cannot be read."""

    default_code = "file_not_found"


class UnsupportedFormatError(LumioError):
    """Raised when no registered reader matches an input file or reader ID is unknown."""

    default_code = "unsupported_format"


class MalformedFileError(LumioError):
    """Raised when a file matches a reader but its structure or numeric payload is corrupt."""

    default_code = "malformed_file"


class UnitConversionError(LumioError):
    """Raised when physical units are missing, incompatible, or contain invalid domain values."""

    default_code = "unit_conversion_error"


class InsufficientSignalError(LumioError):
    """Raised when a spectrum has too few finite samples or inadequate range for an operation."""

    default_code = "insufficient_signal"


class AnalysisNotApplicableError(LumioError):
    """Raised when a requested physical metric is incompatible with the data modality or units."""

    default_code = "analysis_not_applicable"


class DependencyMissingError(LumioError):
    """Raised when an optional extra (e.g. [plot], [webui], [mcp]) is required but not installed."""

    default_code = "dependency_missing"


__all__ = [
    "AnalysisNotApplicableError",
    "DependencyMissingError",
    "InsufficientSignalError",
    "LumioError",
    "LumioFileNotFoundError",
    "MalformedFileError",
    "UnitConversionError",
    "UnsupportedFormatError",
]
