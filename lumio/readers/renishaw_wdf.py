"""Reader for Renishaw WiRE binary WDF (.wdf) Raman spectroscopy files."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from ..errors import MalformedFileError
from ..schema import (
    DiagnosticWarning,
    InstrumentMetadata,
    OpticsIR,
    ProvenanceStep,
    SignalSeries,
)
from .base import (
    ReadOptions,
    compute_source_info,
    read_file_bytes,
    resolve_axes_with_warnings,
)

_WDF_MAGIC = b"WDF1"
_WDF_BLOCK_HEADER_SIZE = 16
_WDF_MAIN_HEADER_MIN = 256

# Renishaw WDF XLST data-unit codes -> (label, canonical_unit)
_WDF_X_UNITS: dict[int, tuple[str, str]] = {
    1: ("Raman Shift", "cm-1"),
    2: ("Wavenumber", "cm-1"),
    3: ("Wavelength", "nm"),
    4: ("Photon Energy", "eV"),
    5: ("Wavelength", "um"),
}

_WDF_Y_UNITS: dict[int, tuple[str, str]] = {
    1: ("Intensity", "intensity_au"),
    3: ("Intensity", "counts"),
}


class RenishawWdfReader:
    """Reader for Renishaw WiRE binary ``.wdf`` Raman spectral files."""

    id: str = "renishaw_wdf"
    display_name: str = "Renishaw WiRE Binary WDF (.wdf)"
    extensions: tuple[str, ...] = (".wdf",)
    priority: int = 85

    def sniff(self, path: Path, head: bytes) -> float:
        if len(head) < 16 or not head.startswith(_WDF_MAGIC):
            return 0.0
        return 0.98 if path.suffix.lower() == ".wdf" else 0.85

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        if len(raw_bytes) < _WDF_MAIN_HEADER_MIN or not raw_bytes.startswith(_WDF_MAGIC):
            raise MalformedFileError(
                f"File {path.name} is not a valid Renishaw WDF1 file or is truncated.",
            )

        _magic, version, hdr_size = struct.unpack_from("<4sIQ", raw_bytes, 0)
        if hdr_size < _WDF_MAIN_HEADER_MIN or hdr_size > len(raw_bytes):
            raise MalformedFileError(
                f"Invalid WDF main header size ({hdr_size}) in {path.name}.",
            )

        (npoints,) = struct.unpack_from("<I", raw_bytes, 60)
        nspectra, _ncount = struct.unpack_from("<QQ", raw_bytes, 64)
        (naccum,) = struct.unpack_from("<I", raw_bytes, 80)
        (laser_wavenumber,) = struct.unpack_from("<f", raw_bytes, 128)
        title = (
            raw_bytes[240 : min(400, hdr_size)]
            .split(b"\x00", 1)[0]
            .decode("utf-8", errors="ignore")
            .strip()
        )

        if npoints == 0:
            raise MalformedFileError(f"Renishaw WDF file {path.name} declares 0 spectral points.")

        # Walk tagged WDF blocks starting right after main header
        blocks: dict[bytes, tuple[int, int]] = {}
        offset = int(hdr_size)
        while offset + _WDF_BLOCK_HEADER_SIZE <= len(raw_bytes):
            b_id, _b_uid, b_size = struct.unpack_from("<4sIQ", raw_bytes, offset)
            if b_size < _WDF_BLOCK_HEADER_SIZE or offset + b_size > len(raw_bytes):
                raise MalformedFileError(
                    f"Corrupt or truncated WDF block {b_id!r} at offset {offset} in {path.name}.",
                )
            blocks[b_id] = (offset + _WDF_BLOCK_HEADER_SIZE, int(b_size - _WDF_BLOCK_HEADER_SIZE))
            offset += int(b_size)

        if b"DATA" not in blocks or b"XLST" not in blocks:
            raise MalformedFileError(
                f"Renishaw WDF file {path.name} is missing required DATA or XLST block.",
            )

        data_off, data_len = blocks[b"DATA"]
        needed_y_bytes = npoints * 4
        if data_len < needed_y_bytes:
            raise MalformedFileError(
                f"WDF DATA block in {path.name} is truncated ({data_len} < {needed_y_bytes} bytes)."
            )
        y_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npoints, offset=data_off).astype(
            np.float64
        )

        xlst_off, xlst_len = blocks[b"XLST"]
        if xlst_len < 8 + npoints * 4:
            raise MalformedFileError(
                f"WDF XLST block in {path.name} is truncated ({xlst_len} bytes)."
            )
        _x_dtype, x_unit_code = struct.unpack_from("<II", raw_bytes, xlst_off)
        x_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npoints, offset=xlst_off + 8).astype(
            np.float64
        )

        if not (np.all(np.isfinite(x_arr)) and np.all(np.isfinite(y_arr))):
            raise MalformedFileError(f"Renishaw WDF file {path.name} contains non-finite values.")

        y_unit_code: int | None = None
        if b"YLST" in blocks:
            ylst_off, ylst_len = blocks[b"YLST"]
            if ylst_len >= 8:
                _y_dtype, y_unit_code = struct.unpack_from("<II", raw_bytes, ylst_off)

        x_label, raw_x_unit = _WDF_X_UNITS.get(x_unit_code, ("Raman Shift", None))
        y_label, raw_y_unit = (
            _WDF_Y_UNITS.get(y_unit_code, ("Intensity", None))
            if y_unit_code is not None
            else ("Intensity", None)
        )

        x_axis, y_axis, warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=raw_x_unit,
            original_x_label=raw_x_unit,
            y_label=y_label,
            raw_y_unit=raw_y_unit,
            original_y_label=raw_y_unit,
            options=options,
        )

        if nspectra > 1:
            warnings.append(
                DiagnosticWarning(
                    code="multi_spectrum_first_only",
                    message=(
                        f"WDF file contains {nspectra} spectra; loaded the first spectrum "
                        "into modality='spectrum_1d'."
                    ),
                )
            )

        excitation_nm = options.excitation_wavelength_nm if options else None
        if excitation_nm is None and np.isfinite(laser_wavenumber) and laser_wavenumber > 0.0:
            excitation_nm = float(1e7 / laser_wavenumber)

        extra: dict[str, str | int | float | bool] = {
            "wdf_version": int(version),
            "nspectra": int(nspectra),
        }
        if title:
            extra["title"] = title

        instrument = InstrumentMetadata(
            vendor="Renishaw",
            model="WiRE",
            averages=int(naccum) if naccum >= 1 else None,
            excitation_wavelength_nm=excitation_nm,
            extra=extra,
        )
        series = SignalSeries(
            x_axis=x_axis,
            y_axis=y_axis,
            x=tuple(float(v) for v in x_arr),
            y=tuple(float(v) for v in y_arr),
        )
        return OpticsIR(
            modality="spectrum_1d",
            source=compute_source_info(path, self.id, raw_bytes),
            instrument=instrument,
            raw=series,
            warnings=warnings,
            provenance=[
                ProvenanceStep(
                    stage="read",
                    algorithm=self.id,
                    params={"points": int(npoints), "nspectra": int(nspectra)},
                )
            ],
        )


__all__ = ["RenishawWdfReader"]
