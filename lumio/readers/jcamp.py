"""Reader for JCAMP-DX (.dx, .jdx, .jcamp) ASCII spectroscopic files."""

from __future__ import annotations

import math
import re
from pathlib import Path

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
    decode_text,
    read_file_bytes,
    resolve_axes_with_warnings,
)

_LDR_RE = re.compile(r"^##([^=]+)=(.*)$")
_NUM_TOKEN_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


class JcampReader:
    """Reader for standard ASCII JCAMP-DX spectroscopic files (XYDATA and XYPOINTS)."""

    id: str = "jcamp"
    display_name: str = "JCAMP-DX ASCII Standard (.dx, .jdx)"
    extensions: tuple[str, ...] = (".dx", ".jdx", ".jcamp")
    priority: int = 70

    def sniff(self, path: Path, head: bytes) -> float:
        if not head or b"\x00" in head[:1024]:
            return 0.0
        try:
            text = head.decode("utf-8", errors="ignore")
        except Exception:
            return 0.0

        upper = text.upper()
        has_title = "##TITLE=" in upper
        has_version = "##JCAMP-DX=" in upper or "##JCAMPDX=" in upper
        has_data_tag = "##XYDATA=" in upper or "##XYPOINTS=" in upper or "##PEAK TABLE=" in upper

        if has_title and has_version:
            return 0.98
        if has_version and has_data_tag:
            return 0.95
        if has_title and has_data_tag:
            return 0.9
        if has_version:
            return 0.85
        if path.suffix.lower() in self.extensions and "##" in upper:
            return 0.6
        return 0.0

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        text = decode_text(raw_bytes, options.encoding if options else "utf-8")

        headers: dict[str, str] = {}
        data_mode: str | None = None
        data_lines: list[str] = []
        current_key: str | None = None

        for raw_line in text.splitlines():
            # Strip JCAMP-DX inline comments starting with $$
            line = raw_line.split("$$", 1)[0].strip()
            if not line:
                continue
            m = _LDR_RE.match(line)
            if m:
                key = self._normalize_key(m.group(1))
                val = m.group(2).strip()
                if key == "END":
                    break
                if key in ("XYDATA", "XYPOINTS", "PEAKTABLE"):
                    data_mode = key
                    headers[key] = val
                    current_key = key
                else:
                    headers[key] = val
                    current_key = key
            elif current_key in ("XYDATA", "XYPOINTS", "PEAKTABLE"):
                data_lines.append(line)
            elif current_key is not None:
                headers[current_key] = f"{headers[current_key]} {line}".strip()

        if data_mode is None or not data_lines:
            raise MalformedFileError(
                f"No supported JCAMP-DX data table (##XYDATA / ##XYPOINTS) found in {path.name}.",
                hint="Ensure the file contains an ASCII XYDATA or XYPOINTS block.",
            )

        xfactor = self._parse_float(headers.get("XFACTOR"), default=1.0, field="XFACTOR")
        yfactor = self._parse_float(headers.get("YFACTOR"), default=1.0, field="YFACTOR")
        firstx = self._parse_optional_float(headers.get("FIRSTX"))
        lastx = self._parse_optional_float(headers.get("LASTX"))
        deltax = self._parse_optional_float(headers.get("DELTAX"))
        npoints = self._parse_optional_int(headers.get("NPOINTS"))

        if data_mode == "XYDATA":
            x_vals, y_vals = self._parse_xydata(
                data_lines,
                xfactor=xfactor,
                yfactor=yfactor,
                firstx=firstx,
                lastx=lastx,
                deltax=deltax,
                npoints=npoints,
            )
        else:
            x_vals, y_vals = self._parse_xypoints(data_lines, xfactor=xfactor, yfactor=yfactor)

        if not x_vals:
            raise MalformedFileError(f"JCAMP-DX data table in {path.name} yielded zero points.")

        warnings: list[DiagnosticWarning] = []
        if npoints is not None and npoints != len(x_vals):
            warnings.append(
                DiagnosticWarning(
                    code="npoints_mismatch",
                    message=f"##NPOINTS={npoints}, but parsed {len(x_vals)} spectral points.",
                )
            )

        raw_x_unit = headers.get("XUNITS")
        raw_y_unit = headers.get("YUNITS")
        data_type = headers.get("DATATYPE", "")
        x_label = self._infer_x_label(raw_x_unit, data_type)
        y_label = self._infer_y_label(raw_y_unit, data_type)

        x_axis, y_axis, unit_warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=raw_x_unit,
            original_x_label=raw_x_unit,
            y_label=y_label,
            raw_y_unit=raw_y_unit,
            original_y_label=raw_y_unit,
            options=options,
        )
        warnings.extend(unit_warnings)

        extra: dict[str, str | int | float | bool] = {}
        for k in ("TITLE", "DATATYPE", "JCAMPDX", "ORIGIN", "OWNER"):
            if k in headers and headers[k]:
                extra[k.lower()] = headers[k]

        acquired_at: str | None = None
        if "DATE" in headers:
            acquired_at = (
                f"{headers['DATE']} {headers['TIME']}".strip()
                if "TIME" in headers
                else headers["DATE"]
            )

        excitation_nm = options.excitation_wavelength_nm if options else None
        if excitation_nm is None:
            for k in ("EXCITATIONWAVELENGTH", "LASERWAVELENGTH"):
                if k in headers:
                    num = self._parse_optional_float(headers[k])
                    if num is not None and num > 0:
                        excitation_nm = num
                        break

        instrument = InstrumentMetadata(
            vendor=headers.get("ORIGIN") or None,
            model=headers.get("SPECTROMETERDATASYSTEM") or None,
            excitation_wavelength_nm=excitation_nm,
            acquired_at=acquired_at,
            extra=extra,
        )

        series = SignalSeries(x_axis=x_axis, y_axis=y_axis, x=tuple(x_vals), y=tuple(y_vals))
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
                        "table": data_mode,
                        "xfactor": xfactor,
                        "yfactor": yfactor,
                        "points": len(x_vals),
                    },
                )
            ],
        )

    def _parse_xydata(
        self,
        data_lines: list[str],
        *,
        xfactor: float,
        yfactor: float,
        firstx: float | None,
        lastx: float | None,
        deltax: float | None,
        npoints: int | None,
    ) -> tuple[list[float], list[float]]:
        rows: list[tuple[float, list[float]]] = []
        total_y = 0

        for idx, line in enumerate(data_lines, start=1):
            # Reject unsupported compressed ASDF squeeze/dif letters cleanly instead of silently misparsing
            if re.search(r"[A-DF-Za-df-z@%]", line):
                raise MalformedFileError(
                    f"Unsupported JCAMP-DX compressed ASDF encoding on data row #{idx}.",
                    hint="Export the JCAMP-DX file using uncompressed AFFN/PAC ASCII format.",
                )
            nums = [float(tok) for tok in _NUM_TOKEN_RE.findall(line)]
            if len(nums) < 2:
                raise MalformedFileError(
                    f"Malformed JCAMP-DX XYDATA row #{idx}: expected X followed by >=1 Y value.",
                )
            x0 = nums[0] * xfactor
            ys = [v * yfactor for v in nums[1:]]
            rows.append((x0, ys))
            total_y += len(ys)

        step = deltax
        if step is None:
            if firstx is not None and lastx is not None and npoints is not None and npoints > 1:
                step = (lastx - firstx) / (npoints - 1)
            elif firstx is not None and lastx is not None and total_y > 1:
                step = (lastx - firstx) / (total_y - 1)
            elif len(rows) >= 2 and len(rows[0][1]) > 0:
                step = (rows[1][0] - rows[0][0]) / len(rows[0][1])
            else:
                step = 1.0

        x_vals: list[float] = []
        y_vals: list[float] = []
        for x0, ys in rows:
            for j, yv in enumerate(ys):
                xv = x0 + j * step
                if not (math.isfinite(xv) and math.isfinite(yv)):
                    raise MalformedFileError("Non-finite numeric value in JCAMP-DX XYDATA.")
                x_vals.append(xv)
                y_vals.append(yv)

        return x_vals, y_vals

    def _parse_xypoints(
        self,
        data_lines: list[str],
        *,
        xfactor: float,
        yfactor: float,
    ) -> tuple[list[float], list[float]]:
        x_vals: list[float] = []
        y_vals: list[float] = []
        for idx, line in enumerate(data_lines, start=1):
            nums = [float(tok) for tok in _NUM_TOKEN_RE.findall(line)]
            if not nums or len(nums) % 2 != 0:
                raise MalformedFileError(
                    f"Malformed JCAMP-DX XYPOINTS row #{idx}: expected even number of X,Y pairs.",
                )
            for i in range(0, len(nums), 2):
                xv = nums[i] * xfactor
                yv = nums[i + 1] * yfactor
                if not (math.isfinite(xv) and math.isfinite(yv)):
                    raise MalformedFileError("Non-finite numeric value in JCAMP-DX XYPOINTS.")
                x_vals.append(xv)
                y_vals.append(yv)
        return x_vals, y_vals

    @staticmethod
    def _normalize_key(raw_key: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", raw_key.upper())

    @staticmethod
    def _parse_float(raw: str | None, *, default: float, field: str) -> float:
        if raw is None or not raw.strip():
            return default
        m = _NUM_TOKEN_RE.search(raw)
        if not m:
            raise MalformedFileError(f"Invalid numeric JCAMP-DX header {field}={raw!r}.")
        val = float(m.group(0))
        if not math.isfinite(val):
            raise MalformedFileError(f"Non-finite JCAMP-DX header {field}={raw!r}.")
        return val

    @staticmethod
    def _parse_optional_float(raw: str | None) -> float | None:
        if raw is None or not raw.strip():
            return None
        m = _NUM_TOKEN_RE.search(raw)
        return float(m.group(0)) if m else None

    @staticmethod
    def _parse_optional_int(raw: str | None) -> int | None:
        if raw is None or not raw.strip():
            return None
        m = re.search(r"[+-]?\d+", raw)
        return int(m.group(0)) if m else None

    @staticmethod
    def _infer_x_label(raw_x_unit: str | None, data_type: str) -> str:
        dt = data_type.lower()
        xu = (raw_x_unit or "").lower()
        if "raman" in dt or "raman" in xu:
            return "Raman Shift"
        if "cm" in xu or "wavenumber" in xu or "infrared" in dt:
            return "Wavenumber"
        if "ev" in xu:
            return "Photon Energy"
        if "thz" in xu:
            return "Frequency"
        return "Wavelength"

    @staticmethod
    def _infer_y_label(raw_y_unit: str | None, data_type: str) -> str:
        yu = (raw_y_unit or "").lower()
        if "absorb" in yu:
            return "Absorbance"
        if "transmi" in yu:
            return "Transmittance"
        if "reflect" in yu:
            return "Reflectance"
        if "irradiance" in yu:
            return "Spectral Irradiance"
        return "Intensity"


__all__ = ["JcampReader"]
