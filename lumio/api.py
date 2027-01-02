"""Unified Python SDK facade shared by CLI, WebUI, and MCP surfaces."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .errors import (
    AnalysisNotApplicableError,
    InsufficientSignalError,
    LumioError,
    UnsupportedFormatError,
)
from .processing import (
    BaselineMethod,
    DeconvModel,
    NormalizeMethod,
    PeakModel,
    PipelineConfig,
    Polarization,
    SmoothMethod,
    TaucTransition,
    run_pipeline,
)
from .readers import ReaderInfo, ReadOptions, list_readers, read_spectrum, resolve_reader
from .render import (
    escape_latex,
    render_cie_diagram_svg,
    render_html_report,
    render_json,
    render_latex,
    render_markdown,
    render_overlay_svg,
    render_svg,
    save_matplotlib_figure,
)
from .schema import (
    BandgapMetrics,
    BeamImageData,
    BeamMetrics,
    ColorimetryMetrics,
    DeconvolutionMetrics,
    DiagnosticWarning,
    InstrumentMetadata,
    OpticsIR,
    PeakFeature,
    ProvenanceStep,
    SignalSeries,
    SourceInfo,
    ThinFilmMetrics,
)


class ParseResult:
    """Ergonomic wrapper around an ``OpticsIR`` providing direct rendering and file export helpers."""

    def __init__(self, ir: OpticsIR) -> None:
        self._ir = ir

    @property
    def ir(self) -> OpticsIR:
        """Return the underlying validated ``OpticsIR`` model."""
        return self._ir

    @property
    def source(self) -> SourceInfo:
        return self._ir.source

    @property
    def instrument(self) -> InstrumentMetadata:
        return self._ir.instrument

    @property
    def raw(self) -> SignalSeries | None:
        return self._ir.raw

    @property
    def beam_image(self) -> BeamImageData | None:
        return self._ir.beam_image

    @property
    def processed(self) -> SignalSeries | None:
        return self._ir.processed

    @property
    def active_signal(self) -> SignalSeries:
        return self._ir.active_signal

    @property
    def baseline(self) -> tuple[float, ...] | None:
        return self._ir.baseline

    @property
    def peaks(self) -> list[PeakFeature]:
        return self._ir.peaks

    @property
    def deconvolution(self) -> DeconvolutionMetrics | None:
        return self._ir.deconvolution

    @property
    def colorimetry(self) -> ColorimetryMetrics | None:
        return self._ir.colorimetry

    @property
    def bandgap(self) -> BandgapMetrics | None:
        return self._ir.bandgap

    @property
    def beam(self) -> BeamMetrics | None:
        return self._ir.beam

    @property
    def thin_film(self) -> ThinFilmMetrics | None:
        return self._ir.thin_film

    @property
    def warnings(self) -> list[DiagnosticWarning]:
        return self._ir.warnings

    @property
    def provenance(self) -> list[ProvenanceStep]:
        return self._ir.provenance

    def to_summary_dict(self) -> dict[str, Any]:
        return self._ir.to_summary_dict()

    def to_json(self, *, include_arrays: bool = True, indent: int = 2) -> str:
        return render_json(self._ir, include_arrays=include_arrays, indent=indent)

    def to_markdown(self) -> str:
        return render_markdown(self._ir)

    def to_latex(self) -> str:
        return render_latex(self._ir)

    def to_svg(
        self,
        *,
        width: int = 900,
        height: int = 520,
        title: str | None = None,
        show_raw: bool = True,
        show_baseline: bool = True,
        show_peaks: bool = True,
    ) -> str:
        return render_svg(
            self._ir,
            width=width,
            height=height,
            title=title,
            show_raw=show_raw,
            show_baseline=show_baseline,
            show_peaks=show_peaks,
        )

    def to_cie_svg(self, *, width: int = 420, height: int = 420, title: str | None = None) -> str:
        return render_cie_diagram_svg(self._ir, width=width, height=height, title=title)

    def to_html(self, *, title: str | None = None) -> str:
        return render_html_report(self._ir, title=title)

    def save_html(self, path: Path | str, *, title: str | None = None) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_html(title=title), encoding="utf-8")
        return out

    def save_json(self, path: Path | str, *, include_arrays: bool = True) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_json(include_arrays=include_arrays), encoding="utf-8")
        return out

    def save_markdown(self, path: Path | str) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_markdown(), encoding="utf-8")
        return out

    def save_latex(self, path: Path | str) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_latex(), encoding="utf-8")
        return out

    def save_svg(self, path: Path | str, **kwargs: Any) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_svg(**kwargs), encoding="utf-8")
        return out

    def save_csv(self, path: Path | str, *, delimiter: str = ",") -> Path:
        if self._ir.modality == "beam_image_2d" or self._ir.raw is None:
            raise AnalysisNotApplicableError(
                "CSV export is only supported for 1D spectral modalities.",
                hint="Export 2D beam profiles as JSON, Markdown, HTML, or SVG.",
            )
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        sig = self._ir.active_signal
        x_hdr = f"{sig.x_axis.label} ({sig.x_axis.unit})"
        y_hdr = f"{sig.y_axis.label} ({sig.y_axis.unit})"
        with out.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, delimiter=delimiter)
            writer.writerow([x_hdr, y_hdr])
            for xv, yv in zip(sig.x, sig.y, strict=True):
                writer.writerow([f"{xv:.10g}", f"{yv:.10g}"])
        return out

    def save(
        self, path: Path | str, *, output_format: str | None = None, include_arrays: bool = True
    ) -> Path:
        """Save rendered output inferring format from file extension or explicit ``output_format``."""
        out = Path(path)
        fmt = (output_format or out.suffix.lstrip(".")).strip().lower()
        if fmt in ("md", "markdown"):
            return self.save_markdown(out)
        if fmt == "json":
            return self.save_json(out, include_arrays=include_arrays)
        if fmt in ("tex", "latex"):
            return self.save_latex(out)
        if fmt == "svg":
            return self.save_svg(out)
        if fmt in ("html", "htm"):
            return self.save_html(out)
        if fmt == "csv":
            return self.save_csv(out, delimiter=",")
        if fmt == "tsv":
            return self.save_csv(out, delimiter="\t")
        if fmt in ("png", "pdf"):
            return save_matplotlib_figure(self._ir, out)
        raise UnsupportedFormatError(
            f"Unsupported output export format {fmt!r} for {out.name}.",
            hint="Supported formats: md, json, tex, svg, html, csv, tsv, png, pdf.",
        )


def inspect(
    path: Path | str,
    *,
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    excitation_wavelength_nm: float | None = None,
    pixel_size_um: float | None = None,
) -> dict[str, Any]:
    """Fast metadata, format detection, and bounded axis summary without heavy processing."""
    resolved_path = Path(path)
    selected_reader, confidence = resolve_reader(resolved_path, reader_id=reader)
    options = ReadOptions(
        x_unit=x_unit,
        y_unit=y_unit,
        excitation_wavelength_nm=excitation_wavelength_nm,
        pixel_size_um=pixel_size_um,
    )
    try:
        ir = selected_reader.read(resolved_path, options=options)
    except (ValidationError, ValueError) as exc:
        raise LumioError(
            f"Invalid inspection parameter: {exc}",
            code="invalid_parameter",
            hint="Verify unit overrides, excitation wavelength (> 0), and pixel pitch (> 0).",
        ) from exc
    summary = ir.to_summary_dict()
    summary["detection"] = {
        "reader": selected_reader.id,
        "display_name": selected_reader.display_name,
        "confidence": round(confidence, 4),
    }
    return summary


def parse(
    path: Path | str,
    *,
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    excitation_wavelength_nm: float | None = None,
    pixel_size_um: float | None = None,
    target_x_unit: str | None = None,
    target_y_unit: str | None = None,
    x_range: tuple[float, float] | None = None,
    baseline: BaselineMethod = "none",
    baseline_lam: float = 1e5,
    baseline_p: float = 0.01,
    baseline_degree: int = 3,
    smooth: SmoothMethod = "none",
    smooth_window: int = 11,
    smooth_polyorder: int = 3,
    smooth_sigma: float = 2.0,
    normalize: NormalizeMethod = "none",
    find_peaks: bool = False,
    peak_model: PeakModel = "gaussian",
    peak_prominence: float | None = None,
    peak_distance: int | None = None,
    max_peaks: int = 20,
    deconvolve: bool = False,
    deconv_model: DeconvModel = "gaussian",
    deconv_centers: Sequence[float] | None = None,
    deconv_n_peaks: int | None = None,
    deconv_max_peaks: int = 6,
    colorimetry: bool = False,
    bandgap: TaucTransition | None = None,
    bandgap_thickness_cm: float | None = None,
    bandgap_window_ev: tuple[float, float] | None = None,
    fit_beam: bool = False,
    thin_film_n: float | None = None,
    thin_film_material: str | None = None,
    thin_film_cauchy: tuple[float, float, float] | None = None,
    thin_film_fit_cauchy: bool = False,
    thin_film_n_substrate: float | str = 1.52,
    thin_film_bounds_nm: tuple[float, float] = (50.0, 2000.0),
    thin_film_angle_deg: float = 0.0,
    thin_film_polarization: Polarization = "unpolarized",
    pipeline_config: PipelineConfig | None = None,
) -> ParseResult:
    """Parse an instrument file into ``OpticsIR`` and execute the deterministic analysis pipeline."""
    options = ReadOptions(
        x_unit=x_unit,
        y_unit=y_unit,
        excitation_wavelength_nm=excitation_wavelength_nm,
        pixel_size_um=pixel_size_um,
    )
    try:
        ir = read_spectrum(path, reader=reader, options=options)

        config = pipeline_config or PipelineConfig(
            target_x_unit=target_x_unit,
            target_y_unit=target_y_unit,
            x_range=x_range,
            baseline=baseline,
            baseline_lam=baseline_lam,
            baseline_p=baseline_p,
            baseline_degree=baseline_degree,
            smooth=smooth,
            smooth_window=smooth_window,
            smooth_polyorder=smooth_polyorder,
            smooth_sigma=smooth_sigma,
            normalize=normalize,
            find_peaks=find_peaks,
            peak_model=peak_model,
            peak_prominence=peak_prominence,
            peak_distance=peak_distance,
            max_peaks=max_peaks,
            deconvolve=deconvolve,
            deconv_model=deconv_model,
            deconv_centers=tuple(float(c) for c in deconv_centers) if deconv_centers else None,
            deconv_n_peaks=deconv_n_peaks,
            deconv_max_peaks=deconv_max_peaks,
            colorimetry=colorimetry,
            bandgap=bandgap,
            bandgap_thickness_cm=bandgap_thickness_cm,
            bandgap_window_ev=bandgap_window_ev,
            fit_beam=fit_beam,
            pixel_size_um=pixel_size_um,
            thin_film_n=thin_film_n,
            thin_film_material=thin_film_material,
            thin_film_cauchy=thin_film_cauchy,
            thin_film_fit_cauchy=thin_film_fit_cauchy,
            thin_film_n_substrate=thin_film_n_substrate,
            thin_film_bounds_nm=thin_film_bounds_nm,
            thin_film_angle_deg=thin_film_angle_deg,
            thin_film_polarization=thin_film_polarization,
        )

        needs_pipeline = any(
            [
                config.target_x_unit is not None,
                config.target_y_unit is not None,
                config.x_range is not None,
                config.baseline != "none",
                config.smooth != "none",
                config.normalize != "none",
                config.find_peaks,
                config.deconvolve,
                config.colorimetry,
                config.bandgap is not None,
                config.fit_beam,
                config.thin_film_n is not None,
                config.thin_film_material is not None,
                config.thin_film_cauchy is not None,
                config.thin_film_fit_cauchy,
            ]
        )
        final_ir = run_pipeline(ir, config) if needs_pipeline else ir
    except (ValidationError, ValueError) as exc:
        raise LumioError(
            f"Invalid analysis parameter: {exc}",
            code="invalid_parameter",
            hint="Check parameter values, ranges, and allowed options.",
        ) from exc
    return ParseResult(final_ir)


def convert(
    input_path: Path | str,
    output_path: Path | str,
    *,
    reader: str | None = None,
    source_x_unit: str | None = None,
    source_y_unit: str | None = None,
    excitation_wavelength_nm: float | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    output_format: str | None = None,
) -> Path:
    """Convert a spectral file's format and/or physical X/Y units and write to ``output_path``."""
    result = parse(
        input_path,
        reader=reader,
        x_unit=source_x_unit,
        y_unit=source_y_unit,
        excitation_wavelength_nm=excitation_wavelength_nm,
        target_x_unit=x_unit,
        target_y_unit=y_unit,
    )
    return result.save(output_path, output_format=output_format)


class BatchComparisonResult:
    """Multi-spectrum batch analysis & comparison result with summary table and overlay exports."""

    def __init__(self, results: list[ParseResult]) -> None:
        if not results:
            raise InsufficientSignalError("BatchComparisonResult requires at least one spectrum.")
        self._results = results

    @property
    def results(self) -> list[ParseResult]:
        return list(self._results)

    def rows(self) -> list[dict[str, Any]]:
        """Build structured tabular comparison rows across all analyzed files."""
        out: list[dict[str, Any]] = []
        for res in self._results:
            ir = res.ir
            sig = ir.active_signal if ir.raw is not None else None
            pk = max(ir.peaks, key=lambda p: p.height) if ir.peaks else None
            c = ir.colorimetry
            bg = ir.bandgap
            tf = ir.thin_film
            out.append(
                {
                    "file_name": ir.source.file_name,
                    "reader": ir.source.reader,
                    "points": sig.point_count if sig is not None else 0,
                    "x_unit": sig.x_axis.unit if sig is not None else "px",
                    "peak_count": len(ir.peaks),
                    "primary_peak": round(pk.center, 3) if pk is not None else None,
                    "primary_fwhm": round(pk.fwhm, 3)
                    if pk is not None and pk.fwhm is not None
                    else None,
                    "cie_x": round(c.cie_x, 4) if c is not None else None,
                    "cie_y": round(c.cie_y, 4) if c is not None else None,
                    "cct_k": round(c.cct_k, 1) if c is not None and c.cct_k is not None else None,
                    "cri_ra": round(c.cri_ra, 1)
                    if c is not None and c.cri_ra is not None
                    else None,
                    "cri_r9": round(c.cri_r9, 1)
                    if c is not None and c.cri_r9 is not None
                    else None,
                    "eg_ev": round(bg.eg_ev, 4) if bg is not None else None,
                    "thickness_nm": round(tf.thickness_nm, 2) if tf is not None else None,
                }
            )
        return out

    def to_markdown(self) -> str:
        """Render a multi-sample Markdown comparison table."""
        rows = self.rows()
        lines = [
            "# Lumio Batch Comparison Report",
            "",
            "| File | Reader | Points | Primary Peak | FWHM | CIE (x, y) | CCT (K) | CRI Ra / R9 | Eg (eV) | Thickness (nm) |",
            "| --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: | ---: |",
        ]
        for r in rows:
            cie_str = f"({r['cie_x']:.4f}, {r['cie_y']:.4f})" if r["cie_x"] is not None else "—"
            cri_str = (
                f"{r['cri_ra']:.1f} / {r['cri_r9']:.1f}"
                if r["cri_ra"] is not None and r["cri_r9"] is not None
                else "—"
            )
            lines.append(
                f"| `{r['file_name']}` | `{r['reader']}` | {r['points']} | "
                f"{r['primary_peak'] if r['primary_peak'] is not None else '—'} | "
                f"{r['primary_fwhm'] if r['primary_fwhm'] is not None else '—'} | "
                f"{cie_str} | {r['cct_k'] if r['cct_k'] is not None else '—'} | "
                f"{cri_str} | {r['eg_ev'] if r['eg_ev'] is not None else '—'} | "
                f"{r['thickness_nm'] if r['thickness_nm'] is not None else '—'} |"
            )
        lines.append("")
        return "\n".join(lines)

    def to_latex(self) -> str:
        """Render a publication-ready booktabs LaTeX comparison table."""
        rows = self.rows()
        lines = [
            "% Generated by Lumio — requires \\usepackage{booktabs}",
            r"\begin{table}[htbp]",
            r"\centering",
            r"\caption{Multi-sample optical measurement comparison.}",
            r"\begin{tabular}{lrrrrrr}",
            r"\toprule",
            r"Sample & Peak & FWHM & CCT (K) & $R_a$ & $E_g$ (eV) & Thickness (nm) \\",
            r"\midrule",
        ]
        for r in rows:
            fname = escape_latex(str(r["file_name"]))
            pk = f"{r['primary_peak']:.3f}" if r["primary_peak"] is not None else "--"
            fw = f"{r['primary_fwhm']:.3f}" if r["primary_fwhm"] is not None else "--"
            cct = f"{r['cct_k']:.1f}" if r["cct_k"] is not None else "--"
            ra = f"{r['cri_ra']:.1f}" if r["cri_ra"] is not None else "--"
            eg = f"{r['eg_ev']:.4f}" if r["eg_ev"] is not None else "--"
            th = f"{r['thickness_nm']:.2f}" if r["thickness_nm"] is not None else "--"
            lines.append(f"\\texttt{{{fname}}} & {pk} & {fw} & {cct} & {ra} & {eg} & {th} \\\\")
        lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])
        return "\n".join(lines)

    def to_csv(self) -> str:
        """Render flat CSV comparison table across all samples."""
        rows = self.rows()
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()

    def to_json(self, *, indent: int = 2) -> str:
        """Serialize batch comparison summary rows and individual bounded summaries to JSON."""
        payload = {
            "count": len(self._results),
            "comparison": self.rows(),
            "items": [r.to_summary_dict() for r in self._results],
        }
        return json.dumps(payload, indent=indent, ensure_ascii=False)

    def to_svg(
        self, *, width: int = 920, height: int = 520, title: str = "Lumio Multi-Spectrum Comparison"
    ) -> str:
        """Render all 1D spectra overlaid in one publication-grade vector SVG."""
        return render_overlay_svg(
            [r.ir for r in self._results], width=width, height=height, title=title
        )

    def save(self, path: Path | str, *, output_format: str | None = None) -> Path:
        """Save batch comparison report or overlay SVG inferring format from extension."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        fmt = (output_format or out.suffix.lstrip(".")).strip().lower()
        if fmt in ("md", "markdown"):
            out.write_text(self.to_markdown(), encoding="utf-8")
            return out
        if fmt == "csv":
            out.write_text(self.to_csv(), encoding="utf-8")
            return out
        if fmt in ("tex", "latex"):
            out.write_text(self.to_latex(), encoding="utf-8")
            return out
        if fmt == "json":
            out.write_text(self.to_json(), encoding="utf-8")
            return out
        if fmt == "svg":
            out.write_text(self.to_svg(), encoding="utf-8")
            return out
        raise UnsupportedFormatError(
            f"Unsupported batch comparison export format {fmt!r}.",
            hint="Supported formats: md, csv, tex, json, svg.",
        )


def compare(
    paths: Sequence[Path | str],
    *,
    reader: str | None = None,
    x_unit: str | None = None,
    y_unit: str | None = None,
    excitation_wavelength_nm: float | None = None,
    target_x_unit: str | None = None,
    target_y_unit: str | None = None,
    baseline: BaselineMethod = "none",
    baseline_lam: float = 1e5,
    smooth: SmoothMethod = "none",
    smooth_window: int = 11,
    normalize: NormalizeMethod = "none",
    find_peaks: bool = False,
    peak_model: PeakModel = "gaussian",
    colorimetry: bool = False,
    bandgap: TaucTransition | None = None,
    thin_film_n: float | None = None,
    thin_film_n_substrate: float = 1.52,
) -> BatchComparisonResult:
    """Analyze multiple spectroscopic files with a shared pipeline for side-by-side comparison."""
    if not paths:
        raise InsufficientSignalError("compare() requires at least one input file path.")
    results = [
        parse(
            p,
            reader=reader,
            x_unit=x_unit,
            y_unit=y_unit,
            excitation_wavelength_nm=excitation_wavelength_nm,
            target_x_unit=target_x_unit,
            target_y_unit=target_y_unit,
            baseline=baseline,
            baseline_lam=baseline_lam,
            smooth=smooth,
            smooth_window=smooth_window,
            normalize=normalize,
            find_peaks=find_peaks,
            peak_model=peak_model,
            colorimetry=colorimetry,
            bandgap=bandgap,
            thin_film_n=thin_film_n,
            thin_film_n_substrate=thin_film_n_substrate,
        )
        for p in paths
    ]
    return BatchComparisonResult(results)


__all__ = [
    "BatchComparisonResult",
    "ParseResult",
    "ReaderInfo",
    "compare",
    "convert",
    "inspect",
    "list_readers",
    "parse",
]
