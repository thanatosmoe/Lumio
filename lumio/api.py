"""Unified Python SDK facade shared by CLI, WebUI, and MCP surfaces."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .errors import UnsupportedFormatError
from .processing import (
    BaselineMethod,
    PeakModel,
    PipelineConfig,
    Polarization,
    SmoothMethod,
    TaucTransition,
    run_pipeline,
)
from .readers import ReaderInfo, ReadOptions, list_readers, read_spectrum, resolve_reader
from .render import render_json, render_latex, render_markdown, render_svg, save_matplotlib_figure
from .schema import (
    BandgapMetrics,
    BeamImageData,
    BeamMetrics,
    ColorimetryMetrics,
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
        if fmt == "csv":
            return self.save_csv(out, delimiter=",")
        if fmt == "tsv":
            return self.save_csv(out, delimiter="\t")
        if fmt in ("png", "pdf"):
            return save_matplotlib_figure(self._ir, out)
        raise UnsupportedFormatError(
            f"Unsupported output export format {fmt!r} for {out.name}.",
            hint="Supported formats: md, json, tex, svg, csv, tsv, png, pdf.",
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
    ir = selected_reader.read(resolved_path, options=options)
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
    baseline: BaselineMethod = "none",
    baseline_lam: float = 1e5,
    baseline_p: float = 0.01,
    baseline_degree: int = 3,
    smooth: SmoothMethod = "none",
    smooth_window: int = 11,
    smooth_polyorder: int = 3,
    smooth_sigma: float = 2.0,
    find_peaks: bool = False,
    peak_model: PeakModel = "gaussian",
    peak_prominence: float | None = None,
    peak_distance: int | None = None,
    max_peaks: int = 20,
    colorimetry: bool = False,
    bandgap: TaucTransition | None = None,
    bandgap_thickness_cm: float | None = None,
    bandgap_window_ev: tuple[float, float] | None = None,
    fit_beam: bool = False,
    thin_film_n: float | None = None,
    thin_film_n_substrate: float = 1.52,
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
    ir = read_spectrum(path, reader=reader, options=options)

    config = pipeline_config or PipelineConfig(
        target_x_unit=target_x_unit,
        target_y_unit=target_y_unit,
        baseline=baseline,
        baseline_lam=baseline_lam,
        baseline_p=baseline_p,
        baseline_degree=baseline_degree,
        smooth=smooth,
        smooth_window=smooth_window,
        smooth_polyorder=smooth_polyorder,
        smooth_sigma=smooth_sigma,
        find_peaks=find_peaks,
        peak_model=peak_model,
        peak_prominence=peak_prominence,
        peak_distance=peak_distance,
        max_peaks=max_peaks,
        colorimetry=colorimetry,
        bandgap=bandgap,
        bandgap_thickness_cm=bandgap_thickness_cm,
        bandgap_window_ev=bandgap_window_ev,
        fit_beam=fit_beam,
        pixel_size_um=pixel_size_um,
        thin_film_n=thin_film_n,
        thin_film_n_substrate=thin_film_n_substrate,
        thin_film_bounds_nm=thin_film_bounds_nm,
        thin_film_angle_deg=thin_film_angle_deg,
        thin_film_polarization=thin_film_polarization,
    )

    needs_pipeline = any(
        [
            config.target_x_unit is not None,
            config.target_y_unit is not None,
            config.baseline != "none",
            config.smooth != "none",
            config.find_peaks,
            config.colorimetry,
            config.bandgap is not None,
            config.fit_beam,
            config.thin_film_n is not None,
        ]
    )
    final_ir = run_pipeline(ir, config) if needs_pipeline else ir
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


__all__ = [
    "ParseResult",
    "ReaderInfo",
    "convert",
    "inspect",
    "list_readers",
    "parse",
]
