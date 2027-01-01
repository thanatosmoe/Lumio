"""Reader plugin protocol, options, and shared ingestion helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from ..errors import LumioFileNotFoundError, MalformedFileError
from ..schema import (
    AxisSpec,
    DiagnosticWarning,
    OpticsIR,
    SourceInfo,
    normalize_x_unit,
    normalize_y_unit,
)

SNIFF_HEAD_BYTES = 8192


@dataclass(frozen=True, slots=True)
class ReadOptions:
    """Optional caller-supplied overrides for ambiguous or unitless instrument files."""

    x_unit: str | None = None
    y_unit: str | None = None
    excitation_wavelength_nm: float | None = None
    pixel_size_um: float | None = None
    x_column: int = 0
    y_column: int = 1
    encoding: str = "utf-8"


@dataclass(frozen=True, slots=True)
class ReaderInfo:
    """Public metadata describing a registered Reader plugin."""

    id: str
    display_name: str
    extensions: tuple[str, ...]
    priority: int


@runtime_checkable
class Reader(Protocol):
    """Protocol implemented by every Lumio instrument format reader."""

    id: str
    display_name: str
    extensions: tuple[str, ...]
    priority: int

    def sniff(self, path: Path, head: bytes) -> float:
        """Return confidence in [0.0, 1.0] inspecting only ``path`` and ``head``.

        Must never read the entire file or raise exceptions.
        """
        ...

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        """Parse ``path`` into a validated immutable ``OpticsIR``."""
        ...


def read_file_bytes(path: Path) -> bytes:
    """Read raw bytes from ``path``, raising typed LumioFileNotFoundError if missing."""
    if not path.exists() or not path.is_file():
        raise LumioFileNotFoundError(
            f"Input file does not exist: {path}",
            hint="Check the file path and ensure the file is readable.",
        )
    try:
        return path.read_bytes()
    except OSError as exc:
        raise LumioFileNotFoundError(
            f"Cannot read input file {path}: {exc}",
            hint="Check file permissions.",
        ) from exc


def read_head_bytes(path: Path, max_bytes: int = SNIFF_HEAD_BYTES) -> bytes:
    """Read up to ``max_bytes`` from the beginning of ``path`` for format sniffing."""
    if not path.exists() or not path.is_file():
        raise LumioFileNotFoundError(
            f"Input file does not exist: {path}",
            hint="Check the file path and ensure the file is readable.",
        )
    try:
        with path.open("rb") as fh:
            return fh.read(max_bytes)
    except OSError as exc:
        raise LumioFileNotFoundError(
            f"Cannot read input file {path}: {exc}",
            hint="Check file permissions.",
        ) from exc


def compute_source_info(path: Path, reader_id: str, raw_bytes: bytes) -> SourceInfo:
    """Build a ``SourceInfo`` provenance record with SHA-256 digest and byte size."""
    return SourceInfo(
        file_name=path.name,
        reader=reader_id,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        bytes=len(raw_bytes),
    )


def decode_text(raw_bytes: bytes, encoding: str = "utf-8") -> str:
    """Decode text instrument files gracefully across UTF-8-SIG, UTF-8, and Latin-1."""
    if b"\x00" in raw_bytes[:4096]:
        raise MalformedFileError(
            "Encountered NUL bytes while decoding a text-based spectral file.",
            hint="This appears to be a binary format; verify the file or pass --format explicitly.",
        )
    for enc in (encoding, "utf-8-sig", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    raise MalformedFileError("Unable to decode file as text.")


def resolve_axes_with_warnings(
    *,
    x_label: str,
    raw_x_unit: str | None,
    original_x_label: str | None,
    y_label: str,
    raw_y_unit: str | None,
    original_y_label: str | None,
    options: ReadOptions | None,
) -> tuple[AxisSpec, AxisSpec, list[DiagnosticWarning]]:
    """Resolve canonical X/Y AxisSpecs, respecting explicit overrides and emitting warnings."""
    warnings: list[DiagnosticWarning] = []

    if options and options.x_unit:
        x_unit = normalize_x_unit(options.x_unit)
        if x_unit == "unknown":
            x_unit = options.x_unit.strip()  # type: ignore[assignment]
    else:
        x_unit = normalize_x_unit(raw_x_unit)
        if x_unit == "unknown":
            warnings.append(
                DiagnosticWarning(
                    code="missing_x_unit",
                    message=(
                        "X-axis physical unit was not declared in the source file; "
                        "marked as 'unknown'. Pass --x-unit to specify explicitly."
                    ),
                )
            )

    if options and options.y_unit:
        y_unit = normalize_y_unit(options.y_unit)
        if y_unit == "unknown":
            y_unit = options.y_unit.strip()  # type: ignore[assignment]
    else:
        y_unit = normalize_y_unit(raw_y_unit)
        if y_unit == "unknown":
            warnings.append(
                DiagnosticWarning(
                    code="missing_y_unit",
                    message=(
                        "Y-axis physical unit was not declared in the source file; "
                        "marked as 'unknown'."
                    ),
                )
            )

    x_axis = AxisSpec(label=x_label, unit=x_unit, original_label=original_x_label)
    y_axis = AxisSpec(label=y_label, unit=y_unit, original_label=original_y_label)
    return x_axis, y_axis, warnings


__all__ = [
    "SNIFF_HEAD_BYTES",
    "ReadOptions",
    "Reader",
    "ReaderInfo",
    "compute_source_info",
    "decode_text",
    "read_file_bytes",
    "read_head_bytes",
    "resolve_axes_with_warnings",
]
