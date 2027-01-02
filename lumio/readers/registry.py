"""Explicit static reader registry, format sniffing, and dispatch."""

from __future__ import annotations

from pathlib import Path

from ..errors import UnsupportedFormatError
from ..schema import OpticsIR
from .agilent_cary import AgilentCaryReader
from .base import Reader, ReaderInfo, ReadOptions, read_head_bytes
from .beam_image import BeamImageReader
from .bruker_opus import BrukerOpusReader
from .delimited import DelimitedReader
from .jcamp import JcampReader
from .ocean_optics import OceanOpticsReader
from .renishaw_wdf import RenishawWdfReader
from .spc import SpcReader
from .thermo_spa import ThermoSpaReader

# Explicit static registry — no dynamic filesystem scanning or globals() mutation.
BUILTIN_READERS: tuple[Reader, ...] = (
    RenishawWdfReader(),
    ThermoSpaReader(),
    BrukerOpusReader(),
    SpcReader(),
    JcampReader(),
    AgilentCaryReader(),
    OceanOpticsReader(),
    BeamImageReader(),
    DelimitedReader(),
)

_READER_MAP: dict[str, Reader] = {r.id: r for r in BUILTIN_READERS}


def list_readers() -> list[ReaderInfo]:
    """Return metadata for all built-in readers ordered by descending priority."""
    ordered = sorted(BUILTIN_READERS, key=lambda r: (-r.priority, r.id))
    return [
        ReaderInfo(
            id=r.id,
            display_name=r.display_name,
            extensions=r.extensions,
            priority=r.priority,
        )
        for r in ordered
    ]


def get_reader(reader_id: str) -> Reader:
    """Look up a registered reader by its exact ID."""
    key = reader_id.strip().lower()
    if key not in _READER_MAP:
        known = ", ".join(sorted(_READER_MAP))
        raise UnsupportedFormatError(
            f"Unknown reader format {reader_id!r}.",
            hint=f"Available readers: {known}. Run 'lumio readers' for details.",
        )
    return _READER_MAP[key]


def sniff_file(path: Path) -> list[tuple[Reader, float]]:
    """Evaluate all registered readers on ``path`` and return non-zero matches sorted best-first."""
    head = read_head_bytes(path)
    matches: list[tuple[Reader, float]] = []
    for reader in BUILTIN_READERS:
        try:
            confidence = float(reader.sniff(path, head))
        except Exception:
            confidence = 0.0
        if confidence > 0.0:
            matches.append((reader, min(confidence, 1.0)))

    matches.sort(key=lambda item: (item[1], item[0].priority), reverse=True)
    return matches


def resolve_reader(path: Path, *, reader_id: str | None = None) -> tuple[Reader, float]:
    """Resolve the best reader for ``path`` (or honor explicit ``reader_id``)."""
    if reader_id and reader_id.strip().lower() != "auto":
        return get_reader(reader_id), 1.0

    matches = sniff_file(path)
    if not matches:
        tried = ", ".join(r.id for r in BUILTIN_READERS)
        raise UnsupportedFormatError(
            f"No registered reader matched {path.name} (tried: {tried}).",
            hint="Check the file format or pass --format <reader_id> explicitly.",
        )
    return matches[0]


def read_spectrum(
    path: Path | str,
    *,
    reader: str | None = None,
    options: ReadOptions | None = None,
) -> OpticsIR:
    """Sniff (or force) a reader and parse ``path`` into an immutable ``OpticsIR``."""
    resolved_path = Path(path)
    selected_reader, _confidence = resolve_reader(resolved_path, reader_id=reader)
    return selected_reader.read(resolved_path, options=options)


__all__ = [
    "BUILTIN_READERS",
    "get_reader",
    "list_readers",
    "read_spectrum",
    "resolve_reader",
    "sniff_file",
]
