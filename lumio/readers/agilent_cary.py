"""Reader for Agilent / Varian Cary WinUV dual-header CSV spectroscopic exports."""

from __future__ import annotations

import csv
import io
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

_CARY_X_RE = re.compile(r"wavelength\s*\(\s*nm\s*\)", re.IGNORECASE)
_CARY_WN_RE = re.compile(r"wavenumber\s*\(\s*cm-?1\s*\)", re.IGNORECASE)


def _is_float(token: str) -> bool:
    try:
        val = float(token.strip())
        return math.isfinite(val)
    except ValueError:
        return False


def _infer_cary_y_axis(header: str) -> tuple[str, str]:
    low = header.strip().lower()
    if "abs" in low:
        return "Absorbance", "absorbance"
    if "%t" in low or "trans" in low:
        return "Transmittance", "transmittance_pct"
    if "%r" in low or "refl" in low:
        return "Reflectance", "reflectance_pct"
    if "int" in low or "count" in low:
        return "Intensity", "counts"
    return header.strip() or "Intensity", "unknown"


class AgilentCaryReader:
    """Reader for Agilent / Varian Cary WinUV dual-header ``.csv`` exports."""

    id: str = "agilent_cary"
    display_name: str = "Agilent / Varian Cary WinUV CSV (.csv)"
    extensions: tuple[str, ...] = (".csv",)
    priority: int = 65

    def sniff(self, path: Path, head: bytes) -> float:
        if path.suffix.lower() != ".csv" or b"\x00" in head:
            return 0.0
        text = head.decode("utf-8", errors="ignore")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) < 4:
            return 0.0

        # Cary WinUV signature:
        # Row 1: Sample name(s) separated by empty columns (non-numeric, not starting with # or Wavelength)
        # Row 2: Explicit "Wavelength (nm),Abs" / "%T" / "%R" header
        row1 = lines[0].strip()
        row2 = lines[1].strip()
        if row1.startswith("#") or _CARY_X_RE.search(row1) or _CARY_WN_RE.search(row1):
            return 0.0
        if "," not in row1 or "," not in row2:
            return 0.0
        if not (_CARY_X_RE.search(row2) or _CARY_WN_RE.search(row2)):
            return 0.0

        cols2 = [c.strip() for c in next(csv.reader([row2]))]
        if len(cols2) < 2:
            return 0.0
        if not (_CARY_X_RE.search(cols2[0]) or _CARY_WN_RE.search(cols2[0])):
            return 0.0

        # Confirm row 3 starts with numeric x, y pair
        cols3 = [c.strip() for c in next(csv.reader([lines[2]]))]
        if len(cols3) < 2 or not (_is_float(cols3[0]) and _is_float(cols3[1])):
            return 0.0

        return 0.92

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        text = decode_text(raw_bytes, options.encoding if options else "utf-8")
        rows = list(csv.reader(io.StringIO(text)))
        non_empty_indexed = [
            (idx, r) for idx, r in enumerate(rows) if any(cell.strip() for cell in r)
        ]
        if len(non_empty_indexed) < 4:
            raise MalformedFileError(
                f"Agilent Cary CSV {path.name} is truncated or lacks dual header rows."
            )

        sample_row = non_empty_indexed[0][1]
        axis_row_idx, axis_row = non_empty_indexed[1]
        if len(axis_row) < 2:
            raise MalformedFileError(f"Invalid Cary axis header row in {path.name}.")

        x_hdr = axis_row[0].strip()
        y_hdr = axis_row[1].strip()
        if _CARY_X_RE.search(x_hdr):
            x_label, x_unit = "Wavelength", "nm"
        elif _CARY_WN_RE.search(x_hdr):
            x_label, x_unit = "Wavenumber", "cm-1"
        else:
            raise MalformedFileError(f"Unrecognized Cary X-axis header {x_hdr!r} in {path.name}.")

        y_label, y_unit = _infer_cary_y_axis(y_hdr)
        sample_name = sample_row[0].strip() if sample_row else ""

        # Count additional sample channels (pairs of non-empty axis headers beyond col 0..1)
        extra_channels = sum(1 for idx in range(2, len(axis_row), 2) if axis_row[idx].strip())

        xs: list[float] = []
        ys: list[float] = []
        footer_meta: dict[str, str] = {}
        in_footer = False

        for row in rows[axis_row_idx + 1 :]:
            if not any(c.strip() for c in row):
                if xs:
                    in_footer = True
                continue
            c0 = row[0].strip() if len(row) > 0 else ""
            c1 = row[1].strip() if len(row) > 1 else ""
            if not in_footer and _is_float(c0) and _is_float(c1):
                xs.append(float(c0))
                ys.append(float(c1))
            else:
                if xs:
                    in_footer = True
                if in_footer:
                    joined = " ".join(c.strip() for c in row if c.strip())
                    if ":" in joined:
                        k, v = joined.split(":", 1)
                        if k.strip() and v.strip():
                            footer_meta[k.strip()] = v.strip()

        if len(xs) < 2:
            raise MalformedFileError(
                f"Agilent Cary CSV {path.name} contains fewer than 2 valid numeric data rows."
            )

        x_axis, y_axis, warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=x_unit,
            original_x_label=x_hdr,
            y_label=y_label,
            raw_y_unit=y_unit,
            original_y_label=y_hdr,
            options=options,
        )

        if extra_channels > 0:
            warnings.append(
                DiagnosticWarning(
                    code="multi_channel_cary",
                    message=(
                        f"Cary CSV contains {extra_channels + 1} sample channels; "
                        f"loaded primary channel '{sample_name or 'Channel 1'}'."
                    ),
                )
            )

        extra: dict[str, str | int | float | bool] = {}
        if sample_name:
            extra["sample_name"] = sample_name
        for k, v in footer_meta.items():
            kl = k.lower()
            if "scan rate" in kl or "sbw" in kl or "data interval" in kl:
                extra[k] = v

        model_name = footer_meta.get("Instrument") or footer_meta.get("Instrument Name")
        acquired_at = footer_meta.get("Collection Time")

        inst = InstrumentMetadata(
            vendor="Agilent / Varian",
            model=model_name,
            acquired_at=acquired_at,
            extra=extra,
        )

        series = SignalSeries(
            x_axis=x_axis,
            y_axis=y_axis,
            x=tuple(xs),
            y=tuple(ys),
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
                        "points": len(xs),
                        "sample_name": sample_name or None,
                        "x_unit": x_axis.unit,
                        "y_unit": y_axis.unit,
                    },
                )
            ],
        )


__all__ = ["AgilentCaryReader"]
