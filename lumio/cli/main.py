"""Typer CLI surface for Lumio (delegates exclusively to lumio.api)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from ..api import compare as api_compare
from ..api import convert as api_convert
from ..api import inspect as api_inspect
from ..api import list_readers as api_list_readers
from ..api import parse as api_parse
from ..errors import DependencyMissingError, LumioError
from ..processing import (
    BaselineMethod,
    DeconvModel,
    NormalizeMethod,
    PeakModel,
    SmoothMethod,
    TaucTransition,
)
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
    pixel_size_um: Annotated[
        float | None,
        typer.Option("--pixel-size-um", help="Detector pixel pitch in um (for 2D beam images)."),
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
            pixel_size_um=pixel_size_um,
        )
    except LumioError as exc:
        _fail(exc)

    if as_json:
        typer.echo(json.dumps(info, indent=2, ensure_ascii=False))
        return

    det = info["detection"]
    typer.echo(f"File:       {info['source']['file_name']} ({info['source']['bytes']:,} bytes)")
    typer.echo(
        f"Reader:     {det['reader']} ({det['display_name']}, confidence={det['confidence']})"
    )
    if info["modality"] == "beam_image_2d" and info.get("beam_image"):
        bi = info["beam_image"]
        typer.echo(f"Frame:      {bi['width']} x {bi['height']} px")
        typer.echo(
            f"Intensity:  {bi['min_val']:.4g} .. {bi['max_val']:.4g} ({bi['intensity_unit']})"
        )
    elif info.get("raw"):
        raw = info["raw"]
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
    file_path: Annotated[Path, typer.Argument(help="Path to raw spectroscopic or beam file.")],
    output: Annotated[
        Path | None,
        typer.Option(
            "--output", "-o", help="Output file (.md, .html, .json, .tex, .svg, .csv, .png)."
        ),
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
    pixel_size_um: Annotated[
        float | None,
        typer.Option("--pixel-size-um", help="Detector pixel pitch in um (for 2D beam images)."),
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
    x_min: Annotated[
        float | None,
        typer.Option("--x-min", help="Lower X bound for ROI crop (requires --x-max)."),
    ] = None,
    x_max: Annotated[
        float | None,
        typer.Option("--x-max", help="Upper X bound for ROI crop (requires --x-min)."),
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
    normalize: Annotated[
        NormalizeMethod,
        typer.Option(
            "--normalize", help="Intensity normalization: none, max, minmax, area, zscore."
        ),
    ] = "none",
    peaks: Annotated[
        bool, typer.Option("--peaks/--no-peaks", help="Detect and fit spectral peaks.")
    ] = False,
    peak_model: Annotated[
        PeakModel,
        typer.Option(
            "--peak-model", help="Peak line-shape model: gaussian, lorentzian, voigt, none."
        ),
    ] = "gaussian",
    deconvolve: Annotated[
        bool,
        typer.Option(
            "--deconvolve/--no-deconvolve",
            help="Globally deconvolve overlapping spectral peaks.",
        ),
    ] = False,
    deconv_model: Annotated[
        DeconvModel,
        typer.Option("--deconv-model", help="Deconvolution basis: gaussian, lorentzian, voigt."),
    ] = "gaussian",
    deconv_n_peaks: Annotated[
        int | None,
        typer.Option("--deconv-n-peaks", help="Target number of deconvolved components."),
    ] = None,
    deconv_centers: Annotated[
        str | None,
        typer.Option(
            "--deconv-centers", help="Comma-separated initial peak centers (e.g. '1350,1580')."
        ),
    ] = None,
    cie: Annotated[
        bool, typer.Option("--cie/--no-cie", help="Compute CIE 1931 2-deg colorimetry, CRI & LER.")
    ] = False,
    bandgap: Annotated[
        TaucTransition | None,
        typer.Option(
            "--bandgap", help="Estimate Tauc optical bandgap: direct_allowed or indirect_allowed."
        ),
    ] = None,
    beam: Annotated[
        bool,
        typer.Option("--beam/--no-beam", help="Fit 2D rotated Gaussian to beam profile image."),
    ] = False,
    thin_film_n: Annotated[
        float | None,
        typer.Option(
            "--thin-film-n", help="Fit single-layer thin-film thickness via TMM using film index n."
        ),
    ] = None,
    thin_film_material: Annotated[
        str | None,
        typer.Option(
            "--thin-film-material",
            help="Dispersive optical material preset (SiO2, TiO2, Si3N4, BK7, Si).",
        ),
    ] = None,
    thin_film_fit_cauchy: Annotated[
        bool,
        typer.Option(
            "--thin-film-fit-cauchy/--no-thin-film-fit-cauchy",
            help="Jointly refine Cauchy dispersion (A, B) alongside film thickness.",
        ),
    ] = False,
    thin_film_n_sub: Annotated[
        float, typer.Option("--thin-film-n-sub", help="Substrate refractive index for TMM fit.")
    ] = 1.52,
    summary_only: Annotated[
        bool, typer.Option("--summary-only", help="Omit raw float arrays when outputting JSON.")
    ] = False,
) -> None:
    """Parse, process, and render an optical measurement to Markdown, HTML, JSON, LaTeX, or SVG."""
    try:
        if (x_min is None) != (x_max is None):
            raise LumioError(
                "Both --x-min and --x-max must be specified together for ROI cropping.",
                code="invalid_parameter",
                hint="Pass both --x-min <low> and --x-max <high>.",
            )
        x_range = (x_min, x_max) if (x_min is not None and x_max is not None) else None
        try:
            parsed_centers = (
                [float(tok.strip()) for tok in deconv_centers.split(",") if tok.strip()]
                if deconv_centers
                else None
            )
        except ValueError as exc:
            raise LumioError(
                f"Invalid --deconv-centers value {deconv_centers!r}: {exc}",
                code="invalid_parameter",
                hint="Pass comma-separated numbers, e.g. --deconv-centers '1350,1580'.",
            ) from exc
        result = api_parse(
            file_path,
            reader=fmt,
            x_unit=x_unit,
            y_unit=y_unit,
            excitation_wavelength_nm=excitation_nm,
            pixel_size_um=pixel_size_um,
            target_x_unit=target_x_unit,
            target_y_unit=target_y_unit,
            x_range=x_range,
            baseline=baseline,
            baseline_lam=baseline_lam,
            baseline_p=baseline_p,
            smooth=smooth,
            smooth_window=smooth_window,
            normalize=normalize,
            find_peaks=peaks,
            peak_model=peak_model,
            deconvolve=deconvolve,
            deconv_model=deconv_model,
            deconv_centers=parsed_centers,
            deconv_n_peaks=deconv_n_peaks,
            colorimetry=cie,
            bandgap=bandgap,
            fit_beam=beam,
            thin_film_n=thin_film_n,
            thin_film_material=thin_film_material,
            thin_film_fit_cauchy=thin_film_fit_cauchy,
            thin_film_n_substrate=thin_film_n_sub,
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
        elif out_fmt in ("html", "htm"):
            sys.stdout.write(result.to_html())
        elif out_fmt == "json":
            sys.stdout.write(result.to_json(include_arrays=not summary_only) + "\n")
        elif out_fmt in ("tex", "latex"):
            sys.stdout.write(result.to_latex())
        elif out_fmt == "svg":
            sys.stdout.write(result.to_svg())
        else:
            typer.echo(
                f"Error [unsupported_format]: Unsupported stdout format {out_fmt!r}. Use md, html, json, tex, or svg.",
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


@app.command("compare")
def cmd_compare(
    files: Annotated[list[Path], typer.Argument(help="Two or more spectral files to compare.")],
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Output comparison table or overlay (.md, .csv, .tex, .json, .svg).",
        ),
    ] = None,
    output_format: Annotated[
        str | None,
        typer.Option("--output-format", help="Explicit output format (md, csv, tex, json, svg)."),
    ] = None,
    target_x_unit: Annotated[
        str | None, typer.Option("--target-x-unit", help="Common target X unit.")
    ] = None,
    baseline: Annotated[
        BaselineMethod, typer.Option("--baseline", help="Baseline subtraction.")
    ] = "none",
    smooth: Annotated[SmoothMethod, typer.Option("--smooth", help="Smoothing filter.")] = "none",
    normalize: Annotated[
        NormalizeMethod, typer.Option("--normalize", help="Intensity normalization.")
    ] = "none",
    peaks: Annotated[bool, typer.Option("--peaks/--no-peaks", help="Detect & fit peaks.")] = False,
    peak_model: Annotated[
        PeakModel, typer.Option("--peak-model", help="Peak line-shape model.")
    ] = "gaussian",
    cie: Annotated[
        bool, typer.Option("--cie/--no-cie", help="Compute CIE 1931 colorimetry & CRI.")
    ] = False,
    bandgap: Annotated[
        TaucTransition | None, typer.Option("--bandgap", help="Estimate Tauc bandgap.")
    ] = None,
) -> None:
    """Compare multiple spectra side-by-side and export summary tables or an overlay SVG."""
    try:
        batch = api_compare(
            files,
            target_x_unit=target_x_unit,
            baseline=baseline,
            smooth=smooth,
            normalize=normalize,
            find_peaks=peaks,
            peak_model=peak_model,
            colorimetry=cie,
            bandgap=bandgap,
        )
        if output is not None:
            written = batch.save(output, output_format=output_format)
            typer.echo(f"Wrote {written}")
            return
        fmt = (output_format or "md").strip().lower()
        if fmt in ("md", "markdown"):
            sys.stdout.write(batch.to_markdown())
        elif fmt == "csv":
            sys.stdout.write(batch.to_csv())
        elif fmt in ("tex", "latex"):
            sys.stdout.write(batch.to_latex())
        elif fmt == "json":
            sys.stdout.write(batch.to_json() + "\n")
        elif fmt == "svg":
            sys.stdout.write(batch.to_svg())
        else:
            typer.echo(f"Error [unsupported_format]: Unsupported stdout format {fmt!r}.", err=True)
            raise typer.Exit(code=1)
    except LumioError as exc:
        _fail(exc)


@app.command("webui")
def cmd_webui(
    host: Annotated[str, typer.Option("--host", help="Bind host address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port number.")] = 7860,
) -> None:
    """Launch the offline interactive local Lumio WebUI."""
    try:
        from ..webui import run_webui
    except ImportError as exc:
        _fail(
            DependencyMissingError(
                f"Optional [webui] dependencies are not installed ({exc}).",
                hint='Install the webui extra: pip install "lumio-optics[webui]"',
            )
        )
    typer.echo(f"Starting Lumio Local WebUI at http://{host}:{port}")
    run_webui(host=host, port=port)


@app.command("mcp")
def cmd_mcp() -> None:
    """Start the Lumio stdio MCP server (stdout reserved exclusively for JSON-RPC)."""
    try:
        from ..mcp import run_mcp_stdio
    except ImportError as exc:
        _fail(
            DependencyMissingError(
                f"Optional [mcp] dependency is not installed ({exc}).",
                hint='Install the mcp extra: pip install "lumio-optics[mcp]"',
            )
        )
    run_mcp_stdio()


__all__ = ["app"]
