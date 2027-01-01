"""Typer CLI surface for Lumio (delegates exclusively to lumio.api)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from ..api import convert as api_convert
from ..api import inspect as api_inspect
from ..api import list_readers as api_list_readers
from ..api import parse as api_parse
from ..errors import LumioError
from ..processing import BaselineMethod, PeakModel, SmoothMethod, TaucTransition
from ..version import __version__

app = typer.Typer(
    name="lumio",
    help="Local-first parsing and deterministic physics analysis for optoelectronic & spectroscopic data.",
    no_args_is_help=True,
    add_completion=False,
)


def _fail(exc: LumioError) -> None:
    typer.echo(f"Error [{exc.code}]: {exc.message}", err=True)
    if exc.hint:
        typer.echo(f"Hint: {exc.hint}", err=True)
    raise typer.Exit(code=1)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"lumio {__version__}")
        raise typer.Exit(code=0)


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show Lumio version and exit.",
        ),
    ] = False,
) -> None:
    """Lumio CLI root callback."""


@app.command("readers")
def cmd_readers(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """List registered instrument format readers and supported extensions."""
    readers = api_list_readers()
    if as_json:
        payload = [
            {
                "id": r.id,
                "display_name": r.display_name,
                "extensions": list(r.extensions),
                "priority": r.priority,
            }
            for r in readers
        ]
        typer.echo(json.dumps(payload, indent=2))
        return

    typer.echo("Registered Lumio Instrument Readers:")
    for r in readers:
        exts = ", ".join(r.extensions)
        typer.echo(f"  - {r.id:<14} (priority={r.priority:>2})  {r.display_name} [{exts}]")


@app.command("inspect")
def cmd_inspect(
    file_path: Annotated[Path, typer.Argument(help="Path to the raw instrument file.")],
    fmt: Annotated[
        str | None, typer.Option("--format", "-f", help="Force reader ID or 'auto'.")
    ] = None,
    x_unit: Annotated[
        str | None, typer.Option("--x-unit", help="Explicit source X-axis unit override.")
    ] = None,
    y_unit: Annotated[
        str | None, typer.Option("--y-unit", help="Explicit source Y-axis unit override.")
    ] = None,
    excitation_nm: Annotated[
        float | None,
        typer.Option("--excitation-nm", help="Laser excitation wavelength in nm (for Raman)."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Emit bounded JSON summary.")] = False,
) -> None:
    """Inspect format detection, instrument metadata, and axis ranges without heavy processing."""
    try:
        info = api_inspect(
            file_path,
            reader=fmt,
            x_unit=x_unit,
            y_unit=y_unit,
            excitation_wavelength_nm=excitation_nm,
        )
    except LumioError as exc:
        _fail(exc)

    if as_json:
        typer.echo(json.dumps(info, indent=2, ensure_ascii=False))
        return

    det = info["detection"]
    raw = info["raw"]
    typer.echo(f"File:       {info['source']['file_name']} ({info['source']['bytes']:,} bytes)")
    typer.echo(
        f"Reader:     {det['reader']} ({det['display_name']}, confidence={det['confidence']})"
    )
    typer.echo(f"Points:     {raw['point_count']}")
    typer.echo(
        f"X Axis:     {raw['x_axis']['label']} [{raw['x_axis']['unit']}] "
        f"({raw['x_min']:.4g} .. {raw['x_max']:.4g})"
    )
    typer.echo(
        f"Y Axis:     {raw['y_axis']['label']} [{raw['y_axis']['unit']}] "
        f"({raw['y_min']:.4g} .. {raw['y_max']:.4g})"
    )
    if info["warnings"]:
        typer.echo("Warnings:")
        for w in info["warnings"]:
            typer.echo(f"  - [{w['code']}] {w['message']}")


@app.command("parse")
def cmd_parse(
    file_path: Annotated[Path, typer.Argument(help="Path to raw spectroscopic file.")],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output file (.md, .json, .tex, .svg, .csv, .png)."),
    ] = None,
    fmt: Annotated[
        str | None, typer.Option("--format", "-f", help="Force reader ID or 'auto'.")
    ] = None,
    output_format: Annotated[
        str | None,
        typer.Option(
            "--output-format",
            help="Explicit output format when printing to stdout or overriding extension.",
        ),
    ] = None,
    x_unit: Annotated[
        str | None, typer.Option("--x-unit", help="Explicit source X-axis unit override.")
    ] = None,
    y_unit: Annotated[
        str | None, typer.Option("--y-unit", help="Explicit source Y-axis unit override.")
    ] = None,
    excitation_nm: Annotated[
        float | None, typer.Option("--excitation-nm", help="Excitation laser wavelength in nm.")
    ] = None,
    target_x_unit: Annotated[
        str | None,
        typer.Option(
            "--target-x-unit", help="Convert X-axis to canonical unit (nm, um, cm-1, eV, THz)."
        ),
    ] = None,
    target_y_unit: Annotated[
        str | None,
        typer.Option("--target-y-unit", help="Convert Y-axis to compatible optical unit."),
    ] = None,
    baseline: Annotated[
        BaselineMethod,
        typer.Option("--baseline", help="Baseline subtraction algorithm: none, als, airpls, poly."),
    ] = "none",
    baseline_lam: Annotated[
        float, typer.Option("--baseline-lam", help="Smoothness penalty lambda for ALS/AirPLS.")
    ] = 1e5,
    baseline_p: Annotated[
        float, typer.Option("--baseline-p", help="Asymmetry parameter p for ALS.")
    ] = 0.01,
    smooth: Annotated[
        SmoothMethod, typer.Option("--smooth", help="Smoothing filter: none, savgol, gaussian.")
    ] = "none",
    smooth_window: Annotated[
        int, typer.Option("--smooth-window", help="Odd window length for Savitzky-Golay smoothing.")
    ] = 11,
    peaks: Annotated[
        bool, typer.Option("--peaks/--no-peaks", help="Detect and fit spectral peaks.")
    ] = False,
    peak_model: Annotated[
        PeakModel,
        typer.Option(
            "--peak-model", help="Peak line-shape model: gaussian, lorentzian, voigt, none."
        ),
    ] = "gaussian",
    cie: Annotated[
        bool, typer.Option("--cie/--no-cie", help="Compute CIE 1931 2-deg colorimetry & CCT.")
    ] = False,
    bandgap: Annotated[
        TaucTransition | None,
        typer.Option(
            "--bandgap", help="Estimate Tauc optical bandgap: direct_allowed or indirect_allowed."
        ),
    ] = None,
    summary_only: Annotated[
        bool, typer.Option("--summary-only", help="Omit raw float arrays when outputting JSON.")
    ] = False,
) -> None:
    """Parse, process, and render an optical spectrum to Markdown, JSON, LaTeX, or SVG."""
    try:
        result = api_parse(
            file_path,
            reader=fmt,
            x_unit=x_unit,
            y_unit=y_unit,
            excitation_wavelength_nm=excitation_nm,
            target_x_unit=target_x_unit,
            target_y_unit=target_y_unit,
            baseline=baseline,
            baseline_lam=baseline_lam,
            baseline_p=baseline_p,
            smooth=smooth,
            smooth_window=smooth_window,
            find_peaks=peaks,
            peak_model=peak_model,
            colorimetry=cie,
            bandgap=bandgap,
        )
        if output is not None:
            written = result.save(
                output,
                output_format=output_format,
                include_arrays=not summary_only,
            )
            typer.echo(f"Wrote {written}")
            return

        out_fmt = (output_format or "md").strip().lower()
        if out_fmt in ("md", "markdown"):
            sys.stdout.write(result.to_markdown())
        elif out_fmt == "json":
            sys.stdout.write(result.to_json(include_arrays=not summary_only) + "\n")
        elif out_fmt in ("tex", "latex"):
            sys.stdout.write(result.to_latex())
        elif out_fmt == "svg":
            sys.stdout.write(result.to_svg())
        else:
            typer.echo(
                f"Error [unsupported_format]: Unsupported stdout format {out_fmt!r}. Use md, json, tex, or svg.",
                err=True,
            )
            raise typer.Exit(code=1)
    except LumioError as exc:
        _fail(exc)


@app.command("convert")
def cmd_convert(
    input_path: Annotated[Path, typer.Argument(help="Input spectral file path.")],
    output: Annotated[
        Path,
        typer.Option(
            "--output", "-o", help="Destination output path (.csv, .tsv, .json, .md, .tex, .svg)."
        ),
    ],
    fmt: Annotated[
        str | None, typer.Option("--format", "-f", help="Force input reader ID or 'auto'.")
    ] = None,
    source_x_unit: Annotated[
        str | None,
        typer.Option("--source-x-unit", help="Declare source X unit if missing in file."),
    ] = None,
    source_y_unit: Annotated[
        str | None,
        typer.Option("--source-y-unit", help="Declare source Y unit if missing in file."),
    ] = None,
    x_unit: Annotated[
        str | None,
        typer.Option("--x-unit", help="Target X-axis physical unit (nm, um, cm-1, eV, THz)."),
    ] = None,
    y_unit: Annotated[
        str | None,
        typer.Option(
            "--y-unit", help="Target Y-axis physical unit (absorbance, transmittance_pct, etc.)."
        ),
    ] = None,
    excitation_nm: Annotated[
        float | None,
        typer.Option("--excitation-nm", help="Laser excitation wavelength in nm (for Raman)."),
    ] = None,
) -> None:
    """Convert raw instrument files across formats and exact CODATA physical units."""
    try:
        written = api_convert(
            input_path,
            output,
            reader=fmt,
            source_x_unit=source_x_unit,
            source_y_unit=source_y_unit,
            excitation_wavelength_nm=excitation_nm,
            x_unit=x_unit,
            y_unit=y_unit,
        )
        typer.echo(f"Converted {input_path.name} -> {written}")
    except LumioError as exc:
        _fail(exc)


__all__ = ["app"]
