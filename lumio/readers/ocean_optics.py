"""Reader for Ocean Insight / OceanView / SpectraSuite ASCII (.txt) files."""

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

_DATA_BEGIN_MARKER = ">>>>>Begin Spectral Data<<<<<"
_DATA_END_MARKER = ">>>>>End Spectral Data<<<<<"
_KV_RE = re.compile(r"^([^:]+):\s*(.*)$")


class OceanOpticsReader:
    """Reader for Ocean Optics / Ocean Insight (OceanView & SpectraSuite) exported text spectra."""

    id: str = "ocean_optics"
    display_name: str = "Ocean Insight / OceanView / SpectraSuite (.txt)"
    extensions: tuple[str, ...] = (".txt", ".sco", ".scope")
    priority: int = 60

    def sniff(self, path: Path, head: bytes) -> float:
        if not head or b"\x00" in head[:1024]:
            return 0.0
        try:
            text = head.decode("utf-8", errors="ignore")
        except Exception:
            return 0.0

        score = 0.0
        if _DATA_BEGIN_MARKER in text:
            score += 0.65
        if (
            "SpectraSuite" in text
            or "OceanView" in text
            or "Ocean Optics" in text
            or "Ocean Insight" in text
        ):
            score += 0.35
        if "Integration Time (" in text:
            score += 0.25
        if "Scans to average:" in text or "Number of Pixels in Spectrum:" in text:
            score += 0.2
        if "Data from " in text and "Node" in text:
            score += 0.2

        return min(score, 1.0) if score >= 0.45 else 0.0

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        text = decode_text(raw_bytes, options.encoding if options else "utf-8")
        lines = text.splitlines()

        header_lines: list[str] = []
        data_lines: list[str] = []
        in_data = False

        for line in lines:
            stripped = line.strip()
            if _DATA_BEGIN_MARKER in stripped:
                in_data = True
                continue
            if _DATA_END_MARKER in stripped:
                break
            if in_data:
                if stripped:
                    data_lines.append(stripped)
            else:
                header_lines.append(stripped)

        if not in_data or not data_lines:
            raise MalformedFileError(
                f"Ocean Optics data block marker '{_DATA_BEGIN_MARKER}' or numeric rows missing in {path.name}.",
                hint="Verify the file is a valid OceanView/SpectraSuite export or pass --format delimited.",
            )

        meta, raw_x_unit, x_label, raw_y_unit, y_label, orig_x, orig_y = self._parse_header(
            header_lines, options
        )

        x_vals: list[float] = []
        y_vals: list[float] = []
        warnings: list[DiagnosticWarning] = []

        for idx, line in enumerate(data_lines, start=1):
            stripped_row = line.strip()
            # Support European decimal commas when rows are tab- or semicolon-delimited
            if "\t" in stripped_row:
                parts = [p.strip().replace(",", ".") for p in stripped_row.split("\t") if p.strip()]
            elif ";" in stripped_row:
                parts = [p.strip().replace(",", ".") for p in stripped_row.split(";") if p.strip()]
            else:
                parts = re.split(r"[, ]+", stripped_row)
            if len(parts) < 2:
                raise MalformedFileError(
                    f"Malformed Ocean Optics spectral row #{idx}: expected at least 2 numeric columns.",
                )
            try:
                xv = float(parts[0])
                yv = float(parts[1])
            except ValueError as exc:
                raise MalformedFileError(
                    f"Non-numeric value on Ocean Optics data row #{idx}: {line!r}",
                ) from exc
            if not (math.isfinite(xv) and math.isfinite(yv)):
                raise MalformedFileError(
                    f"Non-finite value (NaN/Inf) on Ocean Optics data row #{idx}.",
                )
            x_vals.append(xv)
            y_vals.append(yv)

        if not x_vals:
            raise MalformedFileError(f"No spectral points found in {path.name}.")

        expected_pixels = meta.extra.get("number_of_pixels")
        if isinstance(expected_pixels, int) and expected_pixels != len(x_vals):
            warnings.append(
                DiagnosticWarning(
                    code="pixel_count_mismatch",
                    message=(
                        f"Header declared {expected_pixels} pixels, but parsed {len(x_vals)} rows."
                    ),
                )
            )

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

        series = SignalSeries(x_axis=x_axis, y_axis=y_axis, x=tuple(x_vals), y=tuple(y_vals))
        return OpticsIR(
            modality="spectrum_1d",
            source=compute_source_info(path, self.id, raw_bytes),
            instrument=meta,
            raw=series,
            warnings=warnings,
            provenance=[
                ProvenanceStep(
                    stage="read",
                    algorithm=self.id,
                    params={"points": len(x_vals)},
                )
            ],
        )

    def _parse_header(
        self,
        header_lines: list[str],
        options: ReadOptions | None,
    ) -> tuple[InstrumentMetadata, str | None, str, str | None, str, str | None, str | None]:
        vendor: str | None = "Ocean Insight"
        model: str | None = None
        serial: str | None = None
        integration_ms: float | None = None
        averages: int | None = None
        boxcar: int | None = None
        acquired_at: str | None = None
        excitation_nm: float | None = options.excitation_wavelength_nm if options else None
        extra: dict[str, str | int | float | bool] = {}

        raw_x_unit: str | None = None
        x_label = "Wavelength"
        orig_x: str | None = None
        raw_y_unit: str | None = None
        y_label = "Intensity"
        orig_y: str | None = None

        header_joined = "\n".join(header_lines)
        if "SpectraSuite" in header_joined or "Ocean Optics" in header_joined:
            vendor = "Ocean Optics"

        for line in header_lines:
            if not line:
                continue
            m = _KV_RE.match(line)
            if not m:
                if "Absorbance" in line:
                    raw_y_unit = "absorbance"
                    y_label = "Absorbance"
                    orig_y = line
                elif "Transmission" in line or "Transmittance" in line:
                    raw_y_unit = "%T" if "%" in line else "transmittance_pct"
                    y_label = "Transmittance"
                    orig_y = line
                elif "Irradiance" in line:
                    raw_y_unit = "irradiance"
                    y_label = "Spectral Irradiance"
                    orig_y = line
                continue

            key = m.group(1).strip()
            val = m.group(2).strip()
            key_low = key.lower()

            if key_low in ("spectrometers", "spectrometer"):
                serial = val
                if val:
                    # Common Ocean Optics serials like USB4C01234 or HR4C... or QEPRO...
                    model = val.split()[0]
            elif "integration time" in key_low:
                num = self._first_float(val)
                if num is not None and num > 0:
                    if "usec" in key_low or "µs" in key_low or "us)" in key_low:
                        integration_ms = num / 1000.0
                    elif "sec" in key_low and "msec" not in key_low and "ms)" not in key_low:
                        integration_ms = num * 1000.0
                    else:
                        integration_ms = num
            elif "scans to average" in key_low:
                iv = self._first_int(val)
                if iv is not None and iv >= 1:
                    averages = iv
            elif "boxcar" in key_low:
                iv = self._first_int(val)
                if iv is not None and iv >= 0:
                    boxcar = iv
            elif key_low == "date":
                acquired_at = val
            elif "number of pixels" in key_low:
                iv = self._first_int(val)
                if iv is not None:
                    extra["number_of_pixels"] = iv
            elif "electric dark" in key_low:
                extra["electric_dark_correction"] = val.lower() in ("true", "yes", "1", "enabled")
            elif "nonlinearity correction" in key_low:
                extra["nonlinearity_correction"] = val.lower() in ("true", "yes", "1", "enabled")
            elif "xaxis" in key_low or "x-axis" in key_low or "x axis" in key_low:
                orig_x = val
                if "raman" in val.lower() or "cm" in val.lower() or "wavenumber" in val.lower():
                    raw_x_unit = "cm-1"
                    x_label = "Raman Shift" if "raman" in val.lower() else "Wavenumber"
                elif "wavelength" in val.lower() or "nm" in val.lower():
                    raw_x_unit = "nm"
                    x_label = "Wavelength"
                else:
                    raw_x_unit = val
            elif (
                "yaxis" in key_low
                or "y-axis" in key_low
                or "y axis" in key_low
                or key_low == "data type"
            ):
                orig_y = val
                raw_y_unit = val
                if "absorb" in val.lower():
                    y_label = "Absorbance"
                elif "transmi" in val.lower():
                    y_label = "Transmittance"
                elif "reflect" in val.lower():
                    y_label = "Reflectance"
                elif "irradiance" in val.lower():
                    y_label = "Spectral Irradiance"
                elif "count" in val.lower():
                    y_label = "Intensity"
            elif "excitation" in key_low or "laser wavelength" in key_low:
                num = self._first_float(val)
                if num is not None and num > 0 and excitation_nm is None:
                    excitation_nm = num

        # Standard OceanView/SpectraSuite exports declare wavelength in nm when XAxis is not overridden
        if raw_x_unit is None and (
            "Wavelength" in header_joined
            or "SpectraSuite" in header_joined
            or "OceanView" in header_joined
        ):
            raw_x_unit = "nm"
            orig_x = orig_x or "Wavelength (nm)"

        if raw_y_unit is None and (
            "Scope" in header_joined
            or "Counts" in header_joined
            or "Integration Time" in header_joined
        ):
            raw_y_unit = "counts"
            orig_y = orig_y or "Counts"

        meta = InstrumentMetadata(
            vendor=vendor,
            model=model,
            serial_number=serial,
            integration_time_ms=integration_ms,
            averages=averages,
            boxcar_width=boxcar,
            excitation_wavelength_nm=excitation_nm,
            acquired_at=acquired_at,
            extra=extra,
        )
        return meta, raw_x_unit, x_label, raw_y_unit, y_label, orig_x, orig_y

    @staticmethod
    def _first_float(text: str) -> float | None:
        m = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text)
        return float(m.group(0)) if m else None

    @staticmethod
    def _first_int(text: str) -> int | None:
        m = re.search(r"[-+]?\d+", text)
        return int(m.group(0)) if m else None


__all__ = ["OceanOpticsReader"]
