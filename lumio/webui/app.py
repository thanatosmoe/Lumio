"""Offline local FastAPI WebUI backend for Lumio (delegates exclusively to lumio.api)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from ..api import list_readers, parse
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
        excitation_wavelength_nm: Annotated[float | None, Form()] = None,
        pixel_size_um: Annotated[float | None, Form()] = None,
        baseline: Annotated[str, Form()] = "none",
        baseline_lam: Annotated[float, Form()] = 1e5,
        smooth: Annotated[str, Form()] = "none",
        smooth_window: Annotated[int, Form()] = 11,
        find_peaks: Annotated[bool, Form()] = False,
        peak_model: Annotated[str, Form()] = "gaussian",
        colorimetry: Annotated[bool, Form()] = False,
        bandgap: Annotated[str | None, Form()] = None,
        fit_beam: Annotated[bool, Form()] = False,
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

        try:
            if file is not None:
                safe_name = Path(file.filename or "upload.txt").name
                payload = await file.read()
                if not payload:
                    raise HTTPException(status_code=400, detail="Uploaded file is empty.")
                with tempfile.TemporaryDirectory() as td:
                    tmp_path = Path(td) / safe_name
                    tmp_path.write_bytes(payload)
                    result = parse(
                        tmp_path,
                        reader=clean_reader,
                        x_unit=clean_x_unit,
                        y_unit=clean_y_unit,
                        excitation_wavelength_nm=excitation_wavelength_nm,
                        pixel_size_um=pixel_size_um,
                        target_x_unit=clean_target_x,
                        baseline=baseline,  # type: ignore[arg-type]
                        baseline_lam=baseline_lam,
                        smooth=smooth,  # type: ignore[arg-type]
                        smooth_window=smooth_window,
                        find_peaks=find_peaks,
                        peak_model=peak_model,  # type: ignore[arg-type]
                        colorimetry=colorimetry,
                        bandgap=clean_bandgap,  # type: ignore[arg-type]
                        fit_beam=fit_beam,
                    )
            else:
                safe_sample = Path(sample_name or "").name
                sample_path = resolved_samples / safe_sample
                if not sample_path.exists() or not sample_path.is_file():
                    raise HTTPException(
                        status_code=404, detail=f"Built-in sample not found: {safe_sample}"
                    )
                result = parse(
                    sample_path,
                    reader=clean_reader,
                    x_unit=clean_x_unit,
                    y_unit=clean_y_unit,
                    excitation_wavelength_nm=excitation_wavelength_nm,
                    pixel_size_um=pixel_size_um,
                    target_x_unit=clean_target_x,
                    baseline=baseline,  # type: ignore[arg-type]
                    baseline_lam=baseline_lam,
                    smooth=smooth,  # type: ignore[arg-type]
                    smooth_window=smooth_window,
                    find_peaks=find_peaks,
                    peak_model=peak_model,  # type: ignore[arg-type]
                    colorimetry=colorimetry,
                    bandgap=clean_bandgap,  # type: ignore[arg-type]
                    fit_beam=fit_beam,
                )
        except LumioError as exc:
            return JSONResponse(
                status_code=422,
                content={"error": {"code": exc.code, "message": exc.message, "hint": exc.hint}},
            )

        ir = result.ir
        plot_data: dict[str, Any] = {"modality": ir.modality}
        if ir.modality != "beam_image_2d" and ir.raw is not None:
            sig = ir.active_signal
            proc_x, proc_y = _downsample_xy(sig.x, sig.y)
            raw_x, raw_y = _downsample_xy(ir.raw.x, ir.raw.y)
            plot_data.update(
                {
                    "x_label": sig.x_axis.label,
                    "x_unit": sig.x_axis.unit,
                    "y_label": sig.y_axis.label,
                    "y_unit": sig.y_axis.unit,
                    "raw_x": raw_x if ir.raw.x_axis.unit == sig.x_axis.unit else [],
                    "raw_y": raw_y if ir.raw.x_axis.unit == sig.x_axis.unit else [],
                    "proc_x": proc_x,
                    "proc_y": proc_y,
                    "baseline": _downsample_list(ir.baseline) if ir.baseline is not None else [],
                    "has_processed": ir.processed is not None,
                    "peaks": [
                        {
                            "center": p.center,
                            "height": sig.y[p.index] if 0 <= p.index < len(sig.y) else p.height,
                            "fwhm": p.fwhm,
                            "model": p.model,
                            "r_squared": p.r_squared,
                        }
                        for p in ir.peaks
                    ],
                }
            )

        return JSONResponse(
            content={
                "summary": result.to_summary_dict(),
                "plot": plot_data,
                "exports": {
                    "markdown": result.to_markdown(),
                    "latex": result.to_latex(),
                    "svg": result.to_svg(),
                    "json_summary": result.to_json(include_arrays=False),
                },
            }
        )

    return app


def run_webui(*, host: str = "127.0.0.1", port: int = 7860) -> None:
    """Launch the local Lumio WebUI server using uvicorn."""
    import uvicorn

    uvicorn.run(create_app(), host=host, port=port)


__all__ = ["create_app", "run_webui"]
