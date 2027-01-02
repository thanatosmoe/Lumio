"""Reader for Bruker OPUS binary FTIR/Raman/NIR spectral files (.0, .1, .opus)."""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any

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

_OPUS_MAGIC = b"\x0a\x0a\xfe\xfe"
_OPUS_HEADER_SIZE = 24
_OPUS_DIR_ENTRY_SIZE = 12

# OPUS block type masks: low 4 bits encode kind (15 = data array, 7 = data status params)
# High bits encode channel/spectrum type:
#   AB (Absorbance):     data = 0x040F (1039), dstat = 0x0407 (1031)
#   TR (Transmittance):  data = 0x080F (2063), dstat = 0x0807 (2055)
#   RF (Reflectance):    data = 0x100F (4111), dstat = 0x1007 (4103)
#   SC (Single channel): data = 0x000F (15) or 0x004F (79), dstat = 0x0007 (7) or 0x0047 (71)
_OPUS_CHANNEL_PRIORITY: tuple[tuple[int, int, str, str, str], ...] = (
    (0x040F, 0x0407, "AB", "Absorbance", "absorbance"),
    (0x080F, 0x0807, "TR", "Transmittance", "transmittance_frac"),
    (0x100F, 0x1007, "RF", "Reflectance", "reflectance_frac"),
    (0x000F, 0x0007, "SC", "Intensity", "intensity_au"),
    (0x004F, 0x0047, "SC", "Intensity", "intensity_au"),
)

# Text/instrument metadata parameter blocks (Instrument, Sample, Acquisition)
_OPUS_META_TYPES: frozenset[int] = frozenset({32, 48, 64, 96, 160})

_OPUS_X_UNITS: dict[str, tuple[str, str]] = {
    "WN": ("Wavenumber", "cm-1"),
    "WL": ("Wavelength", "um"),
    "NM": ("Wavelength", "nm"),
    "MI": ("Wavelength", "um"),
    "RAMAN": ("Raman Shift", "cm-1"),
}


def _parse_opus_param_block(raw: bytes, offset: int, length: int) -> dict[str, Any]:
    """Decode a Bruker OPUS tagged parameter block (tag[4] + type[2] + words[2] + payload)."""
    params: dict[str, Any] = {}
    pos = offset
    end = min(offset + length, len(raw))

    while pos + 8 <= end:
        tag_raw = raw[pos : pos + 4]
        tag = tag_raw.split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
        if not tag or tag == "END":
            break
        ptype, n_words = struct.unpack_from("<HH", raw, pos + 4)
        payload_bytes = n_words * 2
        payload_start = pos + 8
        payload_end = payload_start + payload_bytes
        if payload_end > end:
            break
        payload = raw[payload_start:payload_end]

        if ptype == 0 and payload_bytes >= 4:
            params[tag] = int(struct.unpack_from("<i", payload, 0)[0])
        elif ptype == 1 and payload_bytes >= 8:
            val = float(struct.unpack_from("<d", payload, 0)[0])
            if math.isfinite(val):
                params[tag] = val
        elif ptype in (2, 3, 4):
            text = payload.split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
            if text:
                params[tag] = text

        # Advance to next 4-byte aligned parameter record
        step = 8 + payload_bytes
        if step % 4 != 0:
            step += 4 - (step % 4)
        pos += max(step, 8)

    return params


class BrukerOpusReader:
    """Reader for Bruker OPUS binary ``.0`` / ``.opus`` FTIR, NIR, and Raman files."""

    id: str = "bruker_opus"
    display_name: str = "Bruker OPUS Binary (.0 / .opus)"
    extensions: tuple[str, ...] = (".0", ".1", ".2", ".opus")
    priority: int = 85

    def sniff(self, path: Path, head: bytes) -> float:
        if len(head) < _OPUS_HEADER_SIZE or not head.startswith(_OPUS_MAGIC):
            return 0.0
        suffix = path.suffix.lower()
        if suffix in self.extensions or (len(suffix) >= 2 and suffix[1:].isdigit()):
            return 0.98
        return 0.90

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        if len(raw_bytes) < _OPUS_HEADER_SIZE or not raw_bytes.startswith(_OPUS_MAGIC):
            raise MalformedFileError(
                f"File {path.name} is not a valid Bruker OPUS binary file or is truncated."
            )

        _version, dir_offset, _max_blocks, cur_blocks = struct.unpack_from("<dIII", raw_bytes, 4)
        if (
            cur_blocks == 0
            or cur_blocks > 4096
            or dir_offset < _OPUS_HEADER_SIZE
            or dir_offset + cur_blocks * _OPUS_DIR_ENTRY_SIZE > len(raw_bytes)
        ):
            raise MalformedFileError(
                f"Invalid OPUS block directory (offset={dir_offset}, blocks={cur_blocks}) in {path.name}."
            )

        blocks: dict[int, tuple[int, int]] = {}
        for i in range(cur_blocks):
            entry_off = dir_offset + i * _OPUS_DIR_ENTRY_SIZE
            btype, chunk_words, ptr = struct.unpack_from("<III", raw_bytes, entry_off)
            blen = chunk_words * 4
            if blen == 0 or ptr + blen > len(raw_bytes):
                continue
            blocks[int(btype)] = (int(ptr), int(blen))

        # Select primary spectral data block + matching parameter block by channel priority
        chosen: tuple[int, int, str, str, str] | None = None
        for entry in _OPUS_CHANNEL_PRIORITY:
            if entry[0] in blocks:
                chosen = entry
                break

        if chosen is None:
            # Conservative fallback: look for any block whose low nibble is 0xF (data) paired with 0x7 (dstat)
            for btype in blocks:
                if (btype & 0x0F) == 0x0F and ((btype & ~0x0F) | 0x07) in blocks:
                    chosen = (btype, (btype & ~0x0F) | 0x07, "DATA", "Intensity", "intensity_au")
                    break

        if chosen is None:
            raise MalformedFileError(
                f"No supported spectral data block found in Bruker OPUS file {path.name}."
            )

        data_type, param_type, chan_code, y_label, y_unit = chosen
        data_off, data_len = blocks[data_type]

        dstat: dict[str, Any] = {}
        if param_type in blocks:
            p_off, p_len = blocks[param_type]
            dstat = _parse_opus_param_block(raw_bytes, p_off, p_len)

        meta_params: dict[str, Any] = {}
        for mtype in _OPUS_META_TYPES:
            if mtype in blocks:
                m_off, m_len = blocks[mtype]
                meta_params.update(_parse_opus_param_block(raw_bytes, m_off, m_len))

        try:
            npt = int(dstat.get("NPT", data_len // 4))
        except (TypeError, ValueError) as exc:
            raise MalformedFileError(
                f"Invalid OPUS NPT parameter ({dstat.get('NPT')!r}) in {path.name}."
            ) from exc
        if npt < 2 or npt * 4 > data_len or data_off + npt * 4 > len(raw_bytes):
            raise MalformedFileError(
                f"OPUS spectral data block length mismatch (NPT={npt}, bytes={data_len}) in {path.name}."
            )

        if "FXV" not in dstat or "LXV" not in dstat:
            raise MalformedFileError(
                f"OPUS file {path.name} is missing required FXV/LXV axis bounds in parameter block."
            )

        try:
            fxv = float(dstat["FXV"])
            lxv = float(dstat["LXV"])
            csf = float(dstat.get("CSF", 1.0))
        except (TypeError, ValueError) as exc:
            raise MalformedFileError(
                f"Non-numeric OPUS FXV/LXV/CSF axis parameter in {path.name}."
            ) from exc
        if not (math.isfinite(fxv) and math.isfinite(lxv)) or fxv == lxv:
            raise MalformedFileError(f"Invalid OPUS FXV/LXV bounds ({fxv}, {lxv}) in {path.name}.")

        if not math.isfinite(csf) or csf == 0.0:
            csf = 1.0

        y_arr = np.frombuffer(raw_bytes, dtype="<f4", count=npt, offset=data_off).astype(np.float64)
        y_arr = y_arr * csf
        x_arr = np.linspace(fxv, lxv, npt, dtype=np.float64)

        if not (np.all(np.isfinite(x_arr)) and np.all(np.isfinite(y_arr))):
            raise MalformedFileError(f"OPUS spectrum in {path.name} contains NaN/Inf values.")

        dxu_raw = dstat.get("DXU")
        dxu = str(dxu_raw).strip().upper() if dxu_raw is not None else None
        x_label, x_unit = _OPUS_X_UNITS.get(dxu, ("X Axis", None)) if dxu else ("X Axis", None)

        x_axis, y_axis, warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=x_unit,
            original_x_label=dxu,
            y_label=y_label,
            raw_y_unit=y_unit,
            original_y_label=chan_code,
            options=options,
        )

        extra: dict[str, str | int | float | bool] = {"opus_channel": chan_code}
        if "SNM" in meta_params:
            extra["sample_name"] = str(meta_params["SNM"])
        if "RES" in meta_params and isinstance(meta_params["RES"], (int, float)):
            extra["resolution_cm1"] = float(meta_params["RES"])

        inst = InstrumentMetadata(
            vendor="Bruker",
            model=str(meta_params["INS"]) if "INS" in meta_params else None,
            acquired_at=str(dstat.get("DAT") or meta_params.get("DAT") or "") or None,
            averages=int(meta_params["NSS"])
            if isinstance(meta_params.get("NSS"), int) and meta_params["NSS"] >= 1
            else None,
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
            instrument=inst,
            raw=series,
            warnings=warnings,
            provenance=[
                ProvenanceStep(
                    stage="read",
                    algorithm=self.id,
                    params={
                        "channel": chan_code,
                        "points": npt,
                        "x_unit": x_axis.unit,
                        "y_unit": y_axis.unit,
                    },
                )
            ],
        )


__all__ = ["BrukerOpusReader"]
