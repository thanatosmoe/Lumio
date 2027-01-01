"""Reader for Thermo Fisher OMNIC binary SPA (.spa) FTIR/Raman spectral files."""

from __future__ import annotations

import math
import struct
from pathlib import Path

import numpy as np

from ..errors import MalformedFileError
from ..schema import (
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

_SPA_MAGIC = b"Spectral Data File"
_SPA_DIR_OFFSET = 304  # 0x130
_SPA_ENTRY_SIZE = 16
_SPA_SEC_HEADER = 2
_SPA_SEC_DATA = 3

_SPA_X_UNITS: dict[int, tuple[str, str]] = {
    1: ("Wavenumber", "cm-1"),
    2: ("Wavelength", "nm"),
    3: ("Wavelength", "um"),
    4: ("Raman Shift", "cm-1"),
}

_SPA_Y_UNITS: dict[int, tuple[str, str]] = {
    1: ("Absorbance", "absorbance"),
    2: ("Transmittance", "transmittance_pct"),
    3: ("Reflectance", "reflectance_pct"),
    4: ("Intensity", "counts"),
    5: ("Intensity", "intensity_au"),
}


class ThermoSpaReader:
    """Reader for Thermo OMNIC binary ``.spa`` FTIR and Raman files."""

    id: str = "thermo_spa"
    display_name: str = "Thermo Fisher OMNIC Binary SPA (.spa)"
    extensions: tuple[str, ...] = (".spa",)
    priority: int = 85

    def sniff(self, path: Path, head: bytes) -> float:
        if len(head) < len(_SPA_MAGIC) or not head.startswith(_SPA_MAGIC):
            return 0.0
        return 0.98 if path.suffix.lower() == ".spa" else 0.85

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        if len(raw_bytes) < _SPA_DIR_OFFSET + _SPA_ENTRY_SIZE or not raw_bytes.startswith(
            _SPA_MAGIC
        ):
            raise MalformedFileError(
                f"File {path.name} is not a valid Thermo OMNIC SPA file or is truncated.",
            )

        title = raw_bytes[30:286].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
        (num_sections,) = struct.unpack_from("<H", raw_bytes, 296)
        if num_sections == 0 or _SPA_DIR_OFFSET + num_sections * _SPA_ENTRY_SIZE > len(raw_bytes):
            raise MalformedFileError(
                f"Invalid SPA section directory (num_sections={num_sections}) in {path.name}.",
            )

        sections: dict[int, tuple[int, int]] = {}
        for i in range(num_sections):
            entry_off = _SPA_DIR_OFFSET + i * _SPA_ENTRY_SIZE
            sec_type, sec_offset, sec_length = struct.unpack_from("<HII", raw_bytes, entry_off)
            if sec_offset + sec_length > len(raw_bytes):
                raise MalformedFileError(
                    f"SPA section type={sec_type} out of bounds in {path.name}.",
                )
            sections[int(sec_type)] = (int(sec_offset), int(sec_length))

        if _SPA_SEC_HEADER not in sections or _SPA_SEC_DATA not in sections:
            raise MalformedFileError(
                f"SPA file {path.name} is missing required header (2) or data (3) section.",
            )

        hdr_off, hdr_len = sections[_SPA_SEC_HEADER]
        if hdr_len < 24:
            raise MalformedFileError(
                f"SPA header section truncated ({hdr_len} bytes) in {path.name}."
            )

        (npts,) = struct.unpack_from("<I", raw_bytes, hdr_off + 4)
        x_unit_code, y_unit_code = struct.unpack_from("<BB", raw_bytes, hdr_off + 8)
        first_x, last_x = struct.unpack_from("<ff", raw_bytes, hdr_off + 16)
        nscans = struct.unpack_from("<I", raw_bytes, hdr_off + 24)[0] if hdr_len >= 28 else 0

        if npts == 0 or not (math.isfinite(first_x) and math.isfinite(last_x)):
            raise MalformedFileError(
                f"Invalid SPA header parameters (npts={npts}, first_x={first_x}, last_x={last_x})."
            )

        data_off, data_len = sections[_SPA_SEC_DATA]
        if data_len < npts * 4:
            raise MalformedFileError(
                f"SPA data section truncated in {path.name} ({data_len} < {npts * 4} bytes)."
            )

        y_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npts, offset=data_off).astype(
            np.float64
        )
        x_arr = np.linspace(float(first_x), float(last_x), int(npts), dtype=np.float64)

        if not (np.all(np.isfinite(x_arr)) and np.all(np.isfinite(y_arr))):
            raise MalformedFileError(f"SPA file {path.name} contains non-finite values.")

        x_label, raw_x_unit = _SPA_X_UNITS.get(x_unit_code, ("Wavenumber", None))
        y_label, raw_y_unit = _SPA_Y_UNITS.get(y_unit_code, ("Intensity", None))

        x_axis, y_axis, warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=raw_x_unit,
            original_x_label=raw_x_unit,
            y_label=y_label,
            raw_y_unit=raw_y_unit,
            original_y_label=raw_y_unit,
            options=options,
        )

        extra: dict[str, str | int | float | bool] = {"sections": int(num_sections)}
        if title:
            extra["title"] = title

        instrument = InstrumentMetadata(
            vendor="Thermo Fisher Scientific",
            model="OMNIC",
            averages=int(nscans) if nscans >= 1 else None,
            excitation_wavelength_nm=options.excitation_wavelength_nm if options else None,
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
                    params={"points": int(npts), "sections": int(num_sections)},
                )
            ],
        )


__all__ = ["ThermoSpaReader"]
