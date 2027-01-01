"""Structured Markdown lab report renderer for OpticsIR."""

from __future__ import annotations

from ..schema import OpticsIR


def _fmt_num(val: float | None, precision: int = 4) -> str:
    if val is None:
        return "—"
    return f"{val:.{precision}f}"


def render_markdown(ir: OpticsIR) -> str:
    """Render an ``OpticsIR`` into a structured Markdown laboratory analysis report."""
    sig = ir.active_signal
    lines: list[str] = [
        f"# Lumio Analysis Report — `{ir.source.file_name}`",
        "",
        "## 1. Source & Measurement Overview",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Source File | `{ir.source.file_name}` ({ir.source.bytes:,} bytes) |",
        f"| Detected Reader | `{ir.source.reader}` |",
        f"| SHA-256 | `{ir.source.sha256[:16]}...` |",
        f"| Modality | `{ir.modality}` |",
        f"| Data Points | {sig.point_count} |",
        f"| X Axis | {sig.x_axis.label} (`{sig.x_axis.unit}`) [{sig.x_min:.4g}, {sig.x_max:.4g}] |",
        f"| Y Axis | {sig.y_axis.label} (`{sig.y_axis.unit}`) [{sig.y_min:.4g}, {sig.y_max:.4g}] |",
    ]

    inst = ir.instrument
    if inst.vendor:
        lines.append(f"| Vendor | {inst.vendor} |")
    if inst.model:
        lines.append(f"| Instrument Model | {inst.model} |")
    if inst.serial_number:
        lines.append(f"| Serial Number | `{inst.serial_number}` |")
    if inst.integration_time_ms is not None:
        lines.append(f"| Integration Time | {inst.integration_time_ms:.4g} ms |")
    if inst.averages is not None:
        lines.append(f"| Scans Averaged | {inst.averages} |")
    if inst.excitation_wavelength_nm is not None:
        lines.append(f"| Excitation Wavelength | {inst.excitation_wavelength_nm:.4g} nm |")
    if inst.acquired_at:
        lines.append(f"| Acquired At | {inst.acquired_at} |")

    if ir.peaks:
        lines.extend(
            [
                "",
                "## 2. Detected & Fitted Peaks",
                "",
                f"| # | Center ({sig.x_axis.unit}) | Height ({sig.y_axis.unit}) | Prominence | FWHM ({sig.x_axis.unit}) | Area | Model | $R^2$ |",
                "| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
            ]
        )
        for i, pk in enumerate(ir.peaks, start=1):
            lines.append(
                f"| {i} | {_fmt_num(pk.center, 3)} | {_fmt_num(pk.height, 4)} | "
                f"{_fmt_num(pk.prominence, 4)} | {_fmt_num(pk.fwhm, 3)} | "
                f"{_fmt_num(pk.area, 3)} | `{pk.model}` | {_fmt_num(pk.r_squared, 5)} |"
            )

    if ir.colorimetry is not None:
        c = ir.colorimetry
        lines.extend(
            [
                "",
                "## CIE 1931 2° Colorimetry",
                "",
                "| Metric | Value |",
                "| --- | ---: |",
                f"| CIE 1931 $(x, y)$ | ({c.cie_x:.4f}, {c.cie_y:.4f}) |",
                f"| CIE 1976 $(u', v')$ | ({c.cie_u_prime:.4f}, {c.cie_v_prime:.4f}) |",
                f"| Correlated Color Temperature (CCT) | {f'{c.cct_k:.1f} K' if c.cct_k is not None else 'N/A'} |",
                f"| Distance from Planckian Locus ($\\Delta uv$) | {f'{c.duv:+.5f}' if c.duv is not None else 'N/A'} |",
                f"| Peak Wavelength | {c.peak_wavelength_nm:.2f} nm |",
                f"| Centroid Wavelength | {c.centroid_wavelength_nm:.2f} nm |",
                f"| Dominant Wavelength | {f'{c.dominant_wavelength_nm:.2f} nm' if c.dominant_wavelength_nm is not None else 'N/A'} |",
            ]
        )

    if ir.bandgap is not None:
        bg = ir.bandgap
        lines.extend(
            [
                "",
                "## Tauc Plot Optical Bandgap",
                "",
                "| Metric | Value |",
                "| --- | ---: |",
                f"| Transition Type | `{bg.transition}` |",
                f"| Optical Bandgap ($E_g$) | {bg.eg_ev:.4f} eV |",
                f"| Linear Fit Range | [{bg.fit_range_ev[0]:.4f}, {bg.fit_range_ev[1]:.4f}] eV |",
                f"| Linear Fit $R^2$ | {bg.r_squared:.5f} |",
            ]
        )

    if ir.warnings:
        lines.extend(["", "## Diagnostic Warnings", ""])
        for w in ir.warnings:
            lines.append(f"- **`{w.code}`**: {w.message}")

    if ir.provenance:
        lines.extend(
            [
                "",
                "## Processing Provenance",
                "",
                "| Step | Stage | Algorithm | Parameters |",
                "| ---: | --- | --- | --- |",
            ]
        )
        for idx, step in enumerate(ir.provenance, start=1):
            param_str = ", ".join(f"`{k}={v}`" for k, v in step.params.items()) or "—"
            lines.append(f"| {idx} | `{step.stage}` | `{step.algorithm}` | {param_str} |")

    lines.append("")
    return "\n".join(lines)


__all__ = ["render_markdown"]
