"""Offline local FastAPI WebUI backend for Lumio (delegates exclusively to lumio.api)."""

from __future__ import annotations

import csv
import io
import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from ..api import compare, list_readers, parse
from ..errors import LumioError
from ..version import __version__

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"


def _downsample_xy(
    xs: tuple[float, ...],
    ys: tuple[float, ...],
    max_points: int = 2000,
) -> tuple[list[float], list[float]]:
    n = len(xs)
    if n <= max_points:
        return list(xs), list(ys)
    step = (n - 1) / (max_points - 1)
    idxs = [min(n - 1, round(i * step)) for i in range(max_points)]
    return [xs[i] for i in idxs], [ys[i] for i in idxs]


def _downsample_list(vals: tuple[float, ...], max_points: int = 2000) -> list[float]:
    n = len(vals)
    if n <= max_points:
        return list(vals)
    step = (n - 1) / (max_points - 1)
    return [vals[min(n - 1, round(i * step))] for i in range(max_points)]


def _signal_to_csv_text(
    x_hdr: str, y_hdr: str, xs: tuple[float, ...], ys: tuple[float, ...]
) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([x_hdr, y_hdr])
    for xv, yv in zip(xs, ys, strict=True):
        writer.writerow([f"{xv:.10g}", f"{yv:.10g}"])
    return buf.getvalue()


def create_app(*, samples_dir: Path | None = None) -> FastAPI:
    """Create the offline-capable Lumio local WebUI FastAPI application."""
    app = FastAPI(
        title="Lumio Local WebUI",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
    )
    resolved_samples = samples_dir if samples_dir is not None else _SAMPLES_DIR

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_path = _STATIC_DIR / "index.html"
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/readers")
    async def api_readers() -> list[dict[str, Any]]:
        return [
            {
                "id": r.id,
                "display_name": r.display_name,
                "extensions": list(r.extensions),
                "priority": r.priority,
            }
            for r in list_readers()
        ]

    @app.get("/api/samples")
    async def api_samples() -> list[dict[str, Any]]:
        if not resolved_samples.exists() or not resolved_samples.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for p in sorted(resolved_samples.iterdir()):
            if p.is_file():
                items.append({"name": p.name, "bytes": p.stat().st_size})
        return items

    @app.post("/api/analyze")
    async def api_analyze(
        file: Annotated[UploadFile | None, File()] = None,
        sample_name: Annotated[str | None, Form()] = None,
        reader: Annotated[str | None, Form()] = None,
        x_unit: Annotated[str | None, Form()] = None,
        y_unit: Annotated[str | None, Form()] = None,
        target_x_unit: Annotated[str | None, Form()] = None,
        x_min: Annotated[float | None, Form()] = None,
        x_max: Annotated[float | None, Form()] = None,
        excitation_wavelength_nm: Annotated[float | None, Form()] = None,
        pixel_size_um: Annotated[float | None, Form()] = None,
        baseline: Annotated[str, Form()] = "none",
        baseline_lam: Annotated[float, Form()] = 1e5,
        smooth: Annotated[str, Form()] = "none",
        smooth_window: Annotated[int, Form()] = 11,
        normalize: Annotated[str, Form()] = "none",
        find_peaks: Annotated[bool, Form()] = False,
        peak_model: Annotated[str, Form()] = "gaussian",
        deconvolve: Annotated[bool, Form()] = False,
        deconv_model: Annotated[str, Form()] = "gaussian",
        deconv_n_peaks: Annotated[int | None, Form()] = None,
        colorimetry: Annotated[bool, Form()] = False,
        bandgap: Annotated[str | None, Form()] = None,
        fit_beam: Annotated[bool, Form()] = False,
        thin_film_n: Annotated[float | None, Form()] = None,
        thin_film_material: Annotated[str | None, Form()] = None,
        thin_film_n_substrate: Annotated[float, Form()] = 1.52,
    ) -> JSONResponse:
        if file is None and not sample_name:
            raise HTTPException(
                status_code=400, detail="Provide either an uploaded file or sample_name."
            )

        clean_reader = (
            reader.strip() if reader and reader.strip() and reader.strip() != "auto" else None
        )
        clean_x_unit = x_unit.strip() if x_unit and x_unit.strip() else None
        clean_y_unit = y_unit.strip() if y_unit and y_unit.strip() else None
        clean_target_x = target_x_unit.strip() if target_x_unit and target_x_unit.strip() else None
        clean_bandgap = (
            bandgap.strip() if bandgap and bandgap.strip() and bandgap.strip() != "none" else None
        )
        clean_material = (
            thin_film_material.strip()
            if thin_film_material
            and thin_film_material.strip()
            and thin_film_material.strip() != "none"
            else None
        )
        if (x_min is None) != (x_max is None):
            return JSONResponse(
                status_code=422,
                content={
                    "error": {
                        "code": "invalid_parameter",
                        "message": "Both x_min and x_max must be specified together for ROI cropping.",
                        "hint": "Provide both x_min and x_max values.",
                    }
                },
            )
        x_range = (x_min, x_max) if (x_min is not None and x_max is not None) else None

        common_kwargs: dict[str, Any] = {
            "reader": clean_reader,
            "x_unit": clean_x_unit,
            "y_unit": clean_y_unit,
            "excitation_wavelength_nm": excitation_wavelength_nm,
            "pixel_size_um": pixel_size_um,
            "target_x_unit": clean_target_x,
            "x_range": x_range,
            "baseline": baseline,
            "baseline_lam": baseline_lam,
            "smooth": smooth,
            "smooth_window": smooth_window,
            "normalize": normalize,
            "find_peaks": find_peaks,
            "peak_model": peak_model,
            "deconvolve": deconvolve,
            "deconv_model": deconv_model,
            "deconv_n_peaks": deconv_n_peaks,
            "colorimetry": colorimetry,
            "bandgap": clean_bandgap,
            "fit_beam": fit_beam,
            "thin_film_n": thin_film_n,
            "thin_film_material": clean_material,
            "thin_film_n_substrate": thin_film_n_substrate,
        }

        try:
            if file is not None:
                safe_name = Path(file.filename or "upload.txt").name
                payload = await file.read()
                if not payload:
                    raise HTTPException(status_code=400, detail="Uploaded file is empty.")
                with tempfile.TemporaryDirectory() as td:
                    tmp_path = Path(td) / safe_name
                    tmp_path.write_bytes(payload)
                    result = parse(tmp_path, **common_kwargs)
            else:
                safe_sample = Path(sample_name or "").name
                sample_path = resolved_samples / safe_sample
                if not sample_path.exists() or not sample_path.is_file():
                    raise HTTPException(
                        status_code=404, detail=f"Built-in sample not found: {safe_sample}"
                    )
                result = parse(sample_path, **common_kwargs)
        except LumioError as exc:
            return JSONResponse(
                status_code=422,
                content={"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}},
            )

        ir = result.ir
        plot_data: dict[str, Any] = {"modality": ir.modality}
        csv_text = ""
        if ir.modality != "beam_image_2d" and ir.raw is not None:
            sig = ir.active_signal
            proc_x, proc_y = _downsample_xy(sig.x, sig.y)
            raw_x, raw_y = _downsample_xy(ir.raw.x, ir.raw.y)
            csv_text = _signal_to_csv_text(
                f"{sig.x_axis.label} ({sig.x_axis.unit})",
                f"{sig.y_axis.label} ({sig.y_axis.unit})",
                sig.x,
                sig.y,
            )
            same_axes_units = (
                ir.raw.x_axis.unit == sig.x_axis.unit
                and ir.raw.y_axis.unit == sig.y_axis.unit
                and ir.raw.y_axis.label == sig.y_axis.label
            )
            plot_data.update(
                {
                    "x_label": sig.x_axis.label,
                    "x_unit": sig.x_axis.unit,
                    "y_label": sig.y_axis.label,
                    "y_unit": sig.y_axis.unit,
                    "raw_x": raw_x if same_axes_units else [],
                    "raw_y": raw_y if same_axes_units else [],
                    "proc_x": proc_x,
                    "proc_y": proc_y,
                    "baseline": _downsample_list(ir.baseline) if ir.baseline is not None else [],
                    "has_processed": ir.processed is not None,
                    "peaks": [
                        {
                            "center": p.center,
                            "height": sig.y[p.index] if 0 <= p.index < len(sig.y) else p.height,
                            "amp": p.height,
                            "fwhm": p.fwhm,
                            "area": p.area,
                            "area_fraction": p.area_fraction,
                            "sigma": p.sigma,
                            "gamma": p.gamma,
                            "offset": p.offset,
                            "model": p.model,
                            "r_squared": p.r_squared,
                        }
                        for p in ir.peaks
                    ],
                    "deconvolution": ir.deconvolution.model_dump(mode="json")
                    if ir.deconvolution is not None
                    else None,
                }
            )

        return JSONResponse(
            content={
                "summary": result.to_summary_dict(),
                "plot": plot_data,
                "exports": {
                    "markdown": result.to_markdown(),
                    "html": result.to_html(),
                    "latex": result.to_latex(),
                    "svg": result.to_svg(),
                    "cie_svg": result.to_cie_svg() if ir.colorimetry is not None else "",
                    "json_summary": result.to_json(include_arrays=False),
                    "csv": csv_text,
                },
            }
        )

    @app.post("/api/compare")
    async def api_compare(
        files: Annotated[list[UploadFile] | None, File()] = None,
        target_x_unit: Annotated[str | None, Form()] = None,
        baseline: Annotated[str, Form()] = "none",
        smooth: Annotated[str, Form()] = "none",
        normalize: Annotated[str, Form()] = "max",
        find_peaks: Annotated[bool, Form()] = True,
        peak_model: Annotated[str, Form()] = "gaussian",
        colorimetry: Annotated[bool, Form()] = False,
        bandgap: Annotated[str | None, Form()] = None,
    ) -> JSONResponse:
        if not files or len(files) < 2:
            raise HTTPException(
                status_code=400,
                detail="Upload at least 2 spectral files for multi-spectrum comparison.",
            )

        clean_target_x = target_x_unit.strip() if target_x_unit and target_x_unit.strip() else None
        clean_bandgap = (
            bandgap.strip() if bandgap and bandgap.strip() and bandgap.strip() != "none" else None
        )

        try:
            with tempfile.TemporaryDirectory() as td:
                paths: list[Path] = []
                for idx, up in enumerate(files):
                    safe_name = Path(up.filename or f"file_{idx + 1}.txt").name
                    # Disambiguate identical basenames cleanly
                    dst = Path(td) / safe_name
                    if dst.exists():
                        dst = Path(td) / f"{idx + 1}_{safe_name}"
                    dst.write_bytes(await up.read())
                    paths.append(dst)

                batch = compare(
                    paths,
                    target_x_unit=clean_target_x,
                    baseline=baseline,  # type: ignore[arg-type]
                    smooth=smooth,  # type: ignore[arg-type]
                    normalize=normalize,  # type: ignore[arg-type]
                    find_peaks=find_peaks,
                    peak_model=peak_model,  # type: ignore[arg-type]
                    colorimetry=colorimetry,
                    bandgap=clean_bandgap,  # type: ignore[arg-type]
                )
                exports_payload = {
                    "markdown": batch.to_markdown(),
                    "csv": batch.to_csv(),
                    "latex": batch.to_latex(),
                    "json_summary": batch.to_json(),
                    "svg": batch.to_svg(),
                }
        except LumioError as exc:
            return JSONResponse(
                status_code=422,
                content={"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}},
            )

        series_out: list[dict[str, Any]] = []
        for res in batch.results:
            if res.ir.modality != "beam_image_2d" and res.ir.raw is not None:
                sig = res.active_signal
                xs, ys = _downsample_xy(sig.x, sig.y, max_points=1200)
                series_out.append(
                    {
                        "name": res.source.file_name,
                        "x": xs,
                        "y": ys,
                        "x_label": sig.x_axis.label,
                        "x_unit": sig.x_axis.unit,
                        "y_label": sig.y_axis.label,
                        "y_unit": sig.y_axis.unit,
                    }
                )

        return JSONResponse(
            content={
                "mode": "compare",
                "rows": batch.rows(),
                "series": series_out,
                "exports": exports_payload,
            }
        )

    return app


def run_webui(*, host: str = "127.0.0.1", port: int = 7860) -> None:
    """Launch the local Lumio WebUI server using uvicorn."""
    import uvicorn

    uvicorn.run(create_app(), host=host, port=port)


__all__ = ["create_app", "run_webui"]
