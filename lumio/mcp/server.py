"""Stdio MCP server for Lumio (stdout strictly reserved for JSON-RPC; logs to stderr)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from ..api import inspect as api_inspect
from ..api import parse as api_parse
from ..errors import LumioError

# Configure logging strictly to stderr so stdout never carries non-JSON-RPC bytes
_logger = logging.getLogger("lumio.mcp")


def _configure_stderr_logging() -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root.addHandler(stderr_handler)
    root.setLevel(logging.WARNING)


def tool_inspect_file(
    path: str,
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    excitation_wavelength_nm: float | None = None,
    pixel_size_um: float | None = None,
) -> dict[str, Any]:
    """Inspect an optical instrument file: reader detection, metadata, and bounded ranges."""
    try:
        return api_inspect(
            path,
            reader=reader,
            x_unit=x_unit,
            y_unit=y_unit,
            excitation_wavelength_nm=excitation_wavelength_nm,
            pixel_size_um=pixel_size_um,
        )
    except LumioError as exc:
        return {"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}}


def tool_analyze_spectrum(
    path: str,
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    excitation_wavelength_nm: float | None = None,
    pixel_size_um: float | None = None,
    target_x_unit: str | None = None,
    x_min: float | None = None,
    x_max: float | None = None,
    baseline: str = "none",
    smooth: str = "none",
    peaks: bool = False,
    peak_model: str = "gaussian",
    deconvolve: bool = False,
    deconv_model: str = "gaussian",
    deconv_n_peaks: int | None = None,
    colorimetry: bool = False,
    bandgap: str | None = None,
    fit_beam: bool = False,
    thin_film_n: float | None = None,
    thin_film_material: str | None = None,
    thin_film_n_substrate: float = 1.52,
) -> dict[str, Any]:
    """Analyze a spectrum or 2D beam image and return a bounded OpticsIR summary (no raw array flood)."""
    try:
        if (x_min is None) != (x_max is None):
            raise LumioError(
                "Both x_min and x_max must be specified together for ROI cropping.",
                code="invalid_parameter",
                hint="Pass both x_min and x_max values.",
            )
        x_range = (x_min, x_max) if (x_min is not None and x_max is not None) else None
        result = api_parse(
            path,
            reader=reader,
            x_unit=x_unit,
            y_unit=y_unit,
            excitation_wavelength_nm=excitation_wavelength_nm,
            pixel_size_um=pixel_size_um,
            target_x_unit=target_x_unit,
            x_range=x_range,
            baseline=baseline,  # type: ignore[arg-type]
            smooth=smooth,  # type: ignore[arg-type]
            find_peaks=peaks,
            peak_model=peak_model,  # type: ignore[arg-type]
            deconvolve=deconvolve,
            deconv_model=deconv_model,  # type: ignore[arg-type]
            deconv_n_peaks=deconv_n_peaks,
            colorimetry=colorimetry,
            bandgap=bandgap,  # type: ignore[arg-type]
            fit_beam=fit_beam,
            thin_film_n=thin_film_n,
            thin_film_material=thin_film_material,
            thin_film_n_substrate=thin_film_n_substrate,
        )
        return result.to_summary_dict()
    except LumioError as exc:
        return {"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}}


def tool_slice_spectrum(
    path: str,
    x_min: float | None = None,
    x_max: float | None = None,
    max_points: int = 200,
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    target_x_unit: str | None = None,
) -> dict[str, Any]:
    """Return a bounded, optionally range-filtered and downsampled (x, y) slice of a 1D spectrum."""
    capped_points = max(2, min(int(max_points), 1000))
    try:
        result = api_parse(
            path,
            reader=reader,
            x_unit=x_unit,
            y_unit=y_unit,
            target_x_unit=target_x_unit,
        )
        if result.ir.modality == "beam_image_2d":
            return {
                "error": {
                    "code": "analysis_not_applicable",
                    "message": "lumio_slice_spectrum applies to 1D spectra, not 2D beam images.",
                    "hint": "Use lumio_analyze_spectrum with fit_beam=True for 2D beam profiles.",
                }
            }
        sig = result.active_signal
        pairs = [
            (xv, yv)
            for xv, yv in zip(sig.x, sig.y, strict=True)
            if (x_min is None or xv >= x_min) and (x_max is None or xv <= x_max)
        ]
        total_in_window = len(pairs)
        if total_in_window > capped_points:
            step = (total_in_window - 1) / (capped_points - 1)
            pairs = [pairs[min(total_in_window - 1, round(i * step))] for i in range(capped_points)]
        return {
            "file_name": result.source.file_name,
            "x_axis": sig.x_axis.model_dump(mode="json"),
            "y_axis": sig.y_axis.model_dump(mode="json"),
            "total_points_in_window": total_in_window,
            "returned_points": len(pairs),
            "x": [p[0] for p in pairs],
            "y": [p[1] for p in pairs],
        }
    except LumioError as exc:
        return {"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}}


def tool_export_report(
    path: str,
    output_path: str,
    format: str = "md",
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    target_x_unit: str | None = None,
    baseline: str = "none",
    smooth: str = "none",
    peaks: bool = False,
    peak_model: str = "gaussian",
    colorimetry: bool = False,
    bandgap: str | None = None,
    fit_beam: bool = False,
    summary_only: bool = False,
) -> dict[str, Any]:
    """Export an analyzed optical report or figure (md, html, json, tex, svg, csv) to disk."""
    try:
        result = api_parse(
            path,
            reader=reader,
            x_unit=x_unit,
            y_unit=y_unit,
            target_x_unit=target_x_unit,
            baseline=baseline,  # type: ignore[arg-type]
            smooth=smooth,  # type: ignore[arg-type]
            find_peaks=peaks,
            peak_model=peak_model,  # type: ignore[arg-type]
            colorimetry=colorimetry,
            bandgap=bandgap,  # type: ignore[arg-type]
            fit_beam=fit_beam,
        )
        written: Path = result.save(
            output_path,
            output_format=format,
            include_arrays=not summary_only,
        )
        return {
            "written_path": str(written.resolve()),
            "bytes": written.stat().st_size,
            "format": format,
            "summary": result.to_summary_dict(),
        }
    except LumioError as exc:
        return {"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}}


def create_mcp_server() -> Any:
    """Create the MCP server exposing Lumio's 4 bounded analysis tools (supports mcp 1.x & 2.x)."""
    try:
        from mcp.server.mcpserver import MCPServer as _ServerCls
    except ImportError:
        from mcp.server.fastmcp import FastMCP as _ServerCls

    _configure_stderr_logging()
    server = _ServerCls("lumio")

    server.tool(name="lumio_inspect_file")(tool_inspect_file)
    server.tool(name="lumio_analyze_spectrum")(tool_analyze_spectrum)
    server.tool(name="lumio_slice_spectrum")(tool_slice_spectrum)
    server.tool(name="lumio_export_report")(tool_export_report)
    return server


def run_mcp_stdio() -> None:
    """Run the Lumio MCP server over stdio (stdout strictly reserved for JSON-RPC frames)."""
    _configure_stderr_logging()
    server = create_mcp_server()
    server.run(transport="stdio")


__all__ = [
    "create_mcp_server",
    "run_mcp_stdio",
    "tool_analyze_spectrum",
    "tool_export_report",
    "tool_inspect_file",
    "tool_slice_spectrum",
]
