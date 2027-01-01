"""Conservative fallback reader for delimited ASCII CSV / TSV / whitespace spectral files."""

from __future__ import annotations

import math
import re
from pathlib import Path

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
    decode_text,
    read_file_bytes,
    resolve_axes_with_warnings,
)

_COMMENT_PREFIXES = ("#", "%", "//")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_KV_COMMENT_RE = re.compile(r"^[#;%]*\s*([A-Za-z0-9 _/\-()]{2,40})\s*[:=]\s*(.+)$")


class DelimitedReader:
    """Generic CSV / TSV / whitespace 2-column (or multi-column) spectral text reader.

    Carries low priority (10) so vendor-specific formats always win when matched.
    """

    id: str = "delimited"
    display_name: str = "Delimited ASCII / CSV / TSV (.csv, .tsv, .txt, .dat)"
    extensions: tuple[str, ...] = (".csv", ".tsv", ".txt", ".dat", ".asc")
    priority: int = 10

    def sniff(self, path: Path, head: bytes) -> float:
        if not head or b"\x00" in head[:1024]:
            return 0.0
        try:
            text = head.decode("utf-8", errors="ignore")
        except Exception:
            return 0.0

        stripped_head = text.lstrip()
        # Never hijack structured non-tabular formats or vendor headers
        if stripped_head.startswith(("{", "[", "<", "##TITLE=", "##JCAMP")):
            return 0.0
        if ">>>>>Begin Spectral Data<<<<<" in text:
            return 0.0

        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        numeric_rows = 0
        for ln in lines[:80]:
            if ln.startswith(_COMMENT_PREFIXES):
                continue
            delim = self._detect_delimiter(ln)
            tokens = self._split_row(ln, delim)
            if len(tokens) >= 2 and all(_FLOAT_RE.match(t) for t in tokens[:2]):
                numeric_rows += 1

        if numeric_rows >= 3:
            return 0.45 if path.suffix.lower() in self.extensions else 0.30
        if numeric_rows >= 2 and path.suffix.lower() in (".csv", ".tsv"):
            return 0.35
        return 0.0

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        text = decode_text(raw_bytes, options.encoding if options else "utf-8")
        lines = text.splitlines()

        x_col = options.x_column if options else 0
        y_col = options.y_column if options else 1
        if x_col < 0 or y_col < 0 or x_col == y_col:
            raise MalformedFileError(
                f"Invalid column selection x_column={x_col}, y_column={y_col}.",
            )

        comment_lines: list[str] = []
        header_tokens: list[str] | None = None
        delimiter: str | None = None
        x_vals: list[float] = []
        y_vals: list[float] = []
        data_started = False

        for line_no, raw_line in enumerate(lines, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue

            if not data_started and stripped.startswith(_COMMENT_PREFIXES):
                comment_lines.append(stripped)
                continue

            cand_delim = delimiter or self._detect_delimiter(stripped)
            tokens = self._split_row(stripped, cand_delim)

            is_numeric = (
                len(tokens) > max(x_col, y_col)
                and _FLOAT_RE.match(tokens[x_col]) is not None
                and _FLOAT_RE.match(tokens[y_col]) is not None
            )

            if is_numeric:
                if delimiter is None:
                    delimiter = cand_delim
                data_started = True
                xv = float(tokens[x_col])
                yv = float(tokens[y_col])
                if not (math.isfinite(xv) and math.isfinite(yv)):
                    raise MalformedFileError(
                        f"Non-finite numeric value on line {line_no} of {path.name}.",
                    )
                x_vals.append(xv)
                y_vals.append(yv)
            elif not data_started:
                # Could be a metadata preamble line or column header row
                if len(tokens) > max(x_col, y_col) and ":" not in stripped:
                    header_tokens = tokens
                else:
                    comment_lines.append(stripped)
            else:
                raise MalformedFileError(
                    f"Malformed numeric row on line {line_no} of {path.name}: {stripped!r}",
                )

        if not x_vals:
            raise MalformedFileError(
                f"No numeric spectral columns found in {path.name}.",
                hint="Ensure the file has at least two numeric columns.",
            )

        orig_x = (
            header_tokens[x_col].strip() if header_tokens and x_col < len(header_tokens) else None
        )
        orig_y = (
            header_tokens[y_col].strip() if header_tokens and y_col < len(header_tokens) else None
        )

        x_label = self._clean_axis_label(orig_x, default="X Axis")
        y_label = self._clean_axis_label(orig_y, default="Intensity")

        x_axis, y_axis, warnings = resolve_axes_with_warnings(
            x_label=x_label,
            raw_x_unit=orig_x,
            original_x_label=orig_x,
            y_label=y_label,
            raw_y_unit=orig_y,
            original_y_label=orig_y,
            options=options,
        )

        instrument = self._extract_metadata(comment_lines, options)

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
                        "delimiter": repr(delimiter or "whitespace"),
                        "x_column": x_col,
                        "y_column": y_col,
                        "points": len(x_vals),
                    },
                )
            ],
        )

    @staticmethod
    def _detect_delimiter(line: str) -> str:
        if "\t" in line:
            return "\t"
        if "," in line:
            return ","
        if ";" in line:
            return ";"
        return "whitespace"

    @staticmethod
    def _split_row(line: str, delim: str) -> list[str]:
        if delim == "whitespace":
            return line.split()
        return [tok.strip().strip('"').strip("'") for tok in line.split(delim)]

    @staticmethod
    def _clean_axis_label(raw: str | None, *, default: str) -> str:
        if not raw:
            return default
        # Strip unit suffix in parentheses for cleaner display label
        cleaned = re.sub(r"\s*[\(\[].*?[\)\]]\s*", " ", raw).strip()
        return cleaned or raw

    @staticmethod
    def _extract_metadata(
        comment_lines: list[str],
        options: ReadOptions | None,
    ) -> InstrumentMetadata:
        vendor: str | None = None
        model: str | None = None
        integration_ms: float | None = None
        excitation_nm: float | None = options.excitation_wavelength_nm if options else None
        extra: dict[str, str | int | float | bool] = {}

        for line in comment_lines:
            m = _KV_COMMENT_RE.match(line)
            if not m:
                continue
            key = m.group(1).strip()
            val = m.group(2).strip()
            key_low = key.lower()
            if "vendor" in key_low or "manufacturer" in key_low:
                vendor = val
            elif "instrument" in key_low or "model" in key_low or "spectrometer" in key_low:
                model = val
            elif "integration" in key_low:
                num_m = re.search(r"[-+]?\d+(?:\.\d+)?", val)
                if num_m:
                    num = float(num_m.group(0))
                    if num > 0:
                        integration_ms = (
                            num / 1000.0 if ("us" in key_low or "usec" in key_low) else num
                        )
            elif ("excitation" in key_low or "laser" in key_low) and excitation_nm is None:
                num_m = re.search(r"[-+]?\d+(?:\.\d+)?", val)
                if num_m and float(num_m.group(0)) > 0:
                    excitation_nm = float(num_m.group(0))
            else:
                slug = re.sub(r"[^a-z0-9]+", "_", key_low).strip("_")
                if slug and len(extra) < 16:
                    extra[slug] = val

        return InstrumentMetadata(
            vendor=vendor,
            model=model,
            integration_time_ms=integration_ms,
            excitation_wavelength_nm=excitation_nm,
            extra=extra,
        )


__all__ = ["DelimitedReader"]
