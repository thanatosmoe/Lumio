"""Reader for Galactic / Thermo / Ocean binary SPC (.spc) spectroscopic files."""

from __future__ import annotations

import math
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

_SPC_MAIN_HEADER_SIZE = 512
_SPC_OLD_HEADER_SIZE = 224
_SPC_SUBHEADER_SIZE = 32
_SPC_VERSION_NEW = 0x4B  # 'K' little-endian new format
_SPC_VERSION_OLD = 0x4D  # 'M' legacy 224-byte format

# ftflgs bit masks
_TSPREC = 0x01  # 16-bit integer Y values
_TALABS = 0x20  # Custom axis labels in fcatxt
_TXYXYS = 0x40  # Each subfile has its own X array
_TXVALS = 0x80  # Non-evenly spaced shared X array follows main header

# Galactic SPC X-axis type codes -> (label, canonical_unit)
_SPC_X_TYPES: dict[int, tuple[str, str]] = {
    1: ("Wavenumber", "cm-1"),
    2: ("Wavelength", "um"),
    3: ("Wavelength", "nm"),
    6: ("Photon Energy", "eV"),
    13: ("Raman Shift", "cm-1"),
    14: ("Photon Energy", "eV"),
}

# Galactic SPC Y-axis type codes -> (label, canonical_unit)
_SPC_Y_TYPES: dict[int, tuple[str, str]] = {
    1: ("Intensity", "intensity_au"),
    2: ("Absorbance", "absorbance"),
    4: ("Intensity", "counts"),
    11: ("Transmittance", "transmittance_frac"),
    12: ("Reflectance", "reflectance_frac"),
    13: ("Intensity", "intensity_au"),
    15: ("Intensity", "intensity_au"),
    18: ("Transmittance", "transmittance_pct"),
    21: ("Spectral Irradiance", "irradiance"),
}


class SpcReader:
    """Reader for Galactic Industries / Thermo / Grams binary ``.spc`` files (new format 0x4B)."""

    id: str = "spc"
    display_name: str = "Galactic / Thermo Binary SPC (.spc)"
    extensions: tuple[str, ...] = (".spc",)
    priority: int = 80

    def sniff(self, path: Path, head: bytes) -> float:
        if len(head) < _SPC_OLD_HEADER_SIZE + _SPC_SUBHEADER_SIZE:
            return 0.0
        fversn = head[1]
        if fversn == _SPC_VERSION_NEW:
            if len(head) < _SPC_MAIN_HEADER_SIZE:
                return 0.0
            fnpts, ffirst, flast, fnsub = struct.unpack_from("<IddI", head, 4)
            if fnpts == 0 and not (head[0] & _TXYXYS):
                return 0.0
            if not (math.isfinite(ffirst) and math.isfinite(flast)):
                return 0.0
            if fnsub > 1_000_000:
                return 0.0
            return 0.95 if path.suffix.lower() == ".spc" else 0.75
        if fversn == _SPC_VERSION_OLD:
            fnpts_f, ffirst_f, flast_f = struct.unpack_from("<fff", head, 4)
            if not (math.isfinite(fnpts_f) and math.isfinite(ffirst_f) and math.isfinite(flast_f)):
                return 0.0
            if fnpts_f < 1.0 or fnpts_f > 10_000_000.0:
                return 0.0
            return 0.90 if path.suffix.lower() == ".spc" else 0.65
        return 0.0

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        if len(raw_bytes) < _SPC_OLD_HEADER_SIZE + _SPC_SUBHEADER_SIZE:
            raise MalformedFileError(
                f"SPC file {path.name} is truncated ({len(raw_bytes)} bytes).",
            )

        ftflgs, fversn = struct.unpack_from("<BB", raw_bytes, 0)
        if fversn == _SPC_VERSION_OLD:
            return self._read_old_format(path, raw_bytes, options)
        if fversn != _SPC_VERSION_NEW:
            raise MalformedFileError(
                f"Unsupported SPC format version byte 0x{fversn:02X} in {path.name} (expected 0x4B or 0x4D).",
            )
        if len(raw_bytes) < _SPC_MAIN_HEADER_SIZE + _SPC_SUBHEADER_SIZE:
            raise MalformedFileError(
                f"SPC file {path.name} is truncated ({len(raw_bytes)} bytes; expected >= 544 bytes).",
            )

        ftflgs, fversn, fexper, fexp = struct.unpack_from("<BBBb", raw_bytes, 0)

        fnpts, ffirst, flast, fnsub = struct.unpack_from("<IddI", raw_bytes, 4)
        fxtype, fytype, _fztype, _fpost = struct.unpack_from("<BBBB", raw_bytes, 28)
        (fdate,) = struct.unpack_from("<I", raw_bytes, 32)
        fres = _decode_cstr(raw_bytes[36:45])
        fsource = _decode_cstr(raw_bytes[45:54])
        fmemo = _decode_cstr(raw_bytes[88:218])
        fcatxt = raw_bytes[218:248]

        if not (math.isfinite(ffirst) and math.isfinite(flast)):
            raise MalformedFileError(f"Non-finite X bounds in SPC main header of {path.name}.")

        offset = _SPC_MAIN_HEADER_SIZE
        shared_x: np.ndarray | None = None
        if (ftflgs & _TXVALS) and not (ftflgs & _TXYXYS):
            if fnpts == 0:
                raise MalformedFileError(f"SPC file {path.name} has fnpts=0 with TXVALS flag set.")
            x_bytes_len = fnpts * 4
            if offset + x_bytes_len > len(raw_bytes):
                raise MalformedFileError(
                    f"SPC file {path.name} is truncated inside shared X array.",
                )
            shared_x = np.frombuffer(raw_bytes, dtype="<f4", count=fnpts, offset=offset).astype(
                np.float64
            )
            offset += x_bytes_len

        if offset + _SPC_SUBHEADER_SIZE > len(raw_bytes):
            raise MalformedFileError(f"SPC file {path.name} is truncated before first subheader.")

        _subflgs, subexp, _subindx, _subtime, _subnext, _subnois, subnpts, subscan = (
            struct.unpack_from("<BbHfffII", raw_bytes, offset)
        )
        offset += _SPC_SUBHEADER_SIZE

        npts = subnpts if ((ftflgs & _TXYXYS) and subnpts > 0) else fnpts
        if npts == 0:
            raise MalformedFileError(f"SPC file {path.name} declares 0 spectral points.")

        if ftflgs & _TXYXYS:
            x_bytes_len = npts * 4
            if offset + x_bytes_len > len(raw_bytes):
                raise MalformedFileError(
                    f"SPC file {path.name} is truncated inside subfile X array.",
                )
            x_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npts, offset=offset).astype(
                np.float64
            )
            offset += x_bytes_len
        elif shared_x is not None:
            x_arr = shared_x
        else:
            x_arr = np.linspace(ffirst, flast, npts, dtype=np.float64)

        # Effective exponent: subheader overrides main header when subexp != 0
        eff_exp = subexp if subexp != 0 else fexp
        if eff_exp == -128:
            y_bytes_len = npts * 4
            if offset + y_bytes_len > len(raw_bytes):
                raise MalformedFileError(
                    f"SPC file {path.name} is truncated inside IEEE float32 Y array.",
                )
            y_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npts, offset=offset).astype(
                np.float64
            )
        elif ftflgs & _TSPREC:
            y_bytes_len = npts * 2
            if offset + y_bytes_len > len(raw_bytes):
                raise MalformedFileError(
                    f"SPC file {path.name} is truncated inside int16 Y array.",
                )
            raw_y = np.frombuffer(raw_bytes, dtype="<i2", count=npts, offset=offset).astype(
                np.float64
            )
            y_arr = raw_y * (2.0 ** (eff_exp - 16))
        else:
            y_bytes_len = npts * 4
            if offset + y_bytes_len > len(raw_bytes):
                raise MalformedFileError(
                    f"SPC file {path.name} is truncated inside int32 Y array.",
                )
            raw_y = np.frombuffer(raw_bytes, dtype="<i4", count=npts, offset=offset).astype(
                np.float64
            )
            y_arr = raw_y * (2.0 ** (eff_exp - 32))

        if not (np.all(np.isfinite(x_arr)) and np.all(np.isfinite(y_arr))):
            raise MalformedFileError(f"SPC file {path.name} contains non-finite X or Y values.")

        warnings: list[DiagnosticWarning] = []
        if fnsub > 1:
            warnings.append(
                DiagnosticWarning(
                    code="multi_subfile_first_only",
                    message=(
                        f"SPC file contains {fnsub} subfiles; only the first subfile was loaded "
                        "into modality='spectrum_1d'."
                    ),
                )
            )

        x_label, raw_x_unit = _SPC_X_TYPES.get(fxtype, ("X Axis", None))
        y_label, raw_y_unit = _SPC_Y_TYPES.get(fytype, ("Intensity", None))
        orig_x = raw_x_unit
        orig_y = raw_y_unit

        if ftflgs & _TALABS:
            custom_parts = [
                p.decode("latin-1", errors="ignore").strip() for p in fcatxt.split(b"\x00")
            ]
            if len(custom_parts) >= 1 and custom_parts[0]:
                orig_x = custom_parts[0]
                if raw_x_unit is None:
                    raw_x_unit = custom_parts[0]
            if len(custom_parts) >= 2 and custom_parts[1]:
                orig_y = custom_parts[1]
                if raw_y_unit is None:
                    raw_y_unit = custom_parts[1]

        x_axis, y_axis, unit_warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=raw_x_unit,
            original_x_label=orig_x,
            y_label=y_label,
            raw_y_unit=raw_y_unit,
            original_y_label=orig_y,
            options=options,
        )
        warnings.extend(unit_warnings)

        acquired_at = _decode_spc_date(fdate)
        extra: dict[str, str | int | float | bool] = {"fexper": int(fexper), "fnsub": int(fnsub)}
        if fres:
            extra["resolution"] = fres
        if fmemo:
            extra["memo"] = fmemo

        instrument = InstrumentMetadata(
            vendor=fsource or "Galactic/Thermo",
            model=fsource or None,
            averages=int(subscan) if subscan >= 1 else None,
            excitation_wavelength_nm=options.excitation_wavelength_nm if options else None,
            acquired_at=acquired_at,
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
                    params={
                        "fversn": f"0x{fversn:02X}",
                        "ftflgs": int(ftflgs),
                        "points": int(npts),
                        "subfiles": int(fnsub),
                    },
                )
            ],
        )

    def _read_old_format(
        self,
        path: Path,
        raw_bytes: bytes,
        options: ReadOptions | None,
    ) -> OpticsIR:
        """Parse legacy Galactic old-format (0x4D, 224-byte header) SPC files."""
        ftflgs = raw_bytes[0]
        (fexp,) = struct.unpack_from("<h", raw_bytes, 2)
        fnpts_f, ffirst, flast = struct.unpack_from("<fff", raw_bytes, 4)
        fxtype, fytype = struct.unpack_from("<BB", raw_bytes, 16)
        npts = int(round(fnpts_f))
        if npts <= 0 or not (math.isfinite(ffirst) and math.isfinite(flast)):
            raise MalformedFileError(f"Invalid legacy 0x4D SPC header in {path.name}.")

        offset = _SPC_OLD_HEADER_SIZE + _SPC_SUBHEADER_SIZE
        if fexp == -128 or fexp == 0x80:
            if offset + npts * 4 > len(raw_bytes):
                raise MalformedFileError(f"Legacy SPC {path.name} truncated in float32 Y payload.")
            y_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npts, offset=offset).astype(
                np.float64
            )
        else:
            if not (-128 <= fexp <= 127):
                raise MalformedFileError(
                    f"Invalid legacy 0x4D SPC exponent fexp={fexp} in {path.name}."
                )
            if ftflgs & _TSPREC:
                if offset + npts * 2 > len(raw_bytes):
                    raise MalformedFileError(
                        f"Legacy SPC {path.name} truncated in int16 Y payload."
                    )
                y_arr = np.frombuffer(raw_bytes, dtype="<i2", count=npts, offset=offset).astype(
                    np.float64
                ) * (2.0 ** (fexp - 16))
            else:
                if offset + npts * 4 > len(raw_bytes):
                    raise MalformedFileError(
                        f"Legacy SPC {path.name} truncated in int32 Y payload."
                    )
                y_arr = np.frombuffer(raw_bytes, dtype="<i4", count=npts, offset=offset).astype(
                    np.float64
                ) * (2.0 ** (fexp - 32))

        x_arr = np.linspace(float(ffirst), float(flast), npts, dtype=np.float64)
        if not (np.all(np.isfinite(x_arr)) and np.all(np.isfinite(y_arr))):
            raise MalformedFileError(f"Legacy SPC {path.name} contains non-finite values.")

        x_label, raw_x_unit = _SPC_X_TYPES.get(fxtype, ("X Axis", None))
        y_label, raw_y_unit = _SPC_Y_TYPES.get(fytype, ("Intensity", None))
        x_axis, y_axis, warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=raw_x_unit,
            original_x_label=raw_x_unit,
            y_label=y_label,
            raw_y_unit=raw_y_unit,
            original_y_label=raw_y_unit,
            options=options,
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
            instrument=InstrumentMetadata(vendor="Galactic (Legacy 0x4D)"),
            raw=series,
            warnings=warnings,
            provenance=[
                ProvenanceStep(
                    stage="read",
                    algorithm=self.id,
                    params={"fversn": "0x4D", "points": npts},
                )
            ],
        )


def _decode_cstr(buf: bytes) -> str:
    return buf.split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()


def _decode_spc_date(fdate: int) -> str | None:
    if fdate == 0:
        return None
    year = (fdate >> 20) & 0xFFF
    month = (fdate >> 16) & 0x0F
    day = (fdate >> 11) & 0x1F
    hour = (fdate >> 6) & 0x1F
    minute = fdate & 0x3F
    if not (
        1900 <= year <= 2200 and 1 <= month <= 12 and 1 <= day <= 31 and hour <= 23 and minute <= 59
    ):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:00"


__all__ = ["SpcReader"]
