"""Structured Markdown lab report renderer for OpticsIR (1D spectra & 2D beam profiles)."""

from __future__ import annotations

from ..schema import OpticsIR


def _fmt_num(val: float | None, precision: int = 4) -> str:
    if val is None:
        return "—"
    return f"{val:.{precision}f}"


def render_markdown(ir: OpticsIR) -> str:
    """Render an ``OpticsIR`` into a structured Markdown laboratory analysis report."""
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
    ]

    if ir.modality == "beam_image_2d" and ir.beam_image is not None:
        bi = ir.beam_image
        lines.append(f"| Frame Dimensions | {bi.width} × {bi.height} px |")
        lines.append(
            f"| Intensity Range | [{bi.min_val:.4g}, {bi.max_val:.4g}] ({bi.intensity_unit}) |"
        )
        if bi.pixel_size_um is not None:
            lines.append(f"| Pixel Pitch | {bi.pixel_size_um:.4g} um |")
    else:
        sig = ir.active_signal
        lines.append(f"| Data Points | {sig.point_count} |")
        lines.append(
            f"| X Axis | {sig.x_axis.label} (`{sig.x_axis.unit}`) [{sig.x_min:.4g}, {sig.x_max:.4g}] |"
        )
        lines.append(
            f"| Y Axis | {sig.y_axis.label} (`{sig.y_axis.unit}`) [{sig.y_min:.4g}, {sig.y_max:.4g}] |"
        )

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

    if ir.peaks and ir.raw is not None:
        sig = ir.active_signal
        has_frac = any(pk.area_fraction is not None for pk in ir.peaks)
        lines.extend(["", "## 2. Detected & Fitted Peaks", ""])
        if ir.deconvolution is not None:
            d = ir.deconvolution
            lines.append(
                f"> Global **{d.model}** deconvolution ({d.component_count} components, "
                f"range `[{d.x_range[0]:.4g}, {d.x_range[1]:.4g}] {sig.x_axis.unit}`, "
                f"$R^2 = {d.r_squared:.5f}$, $\\text{{RMSE}} = {d.rmse:.4g}$)."
            )
            lines.append("")
        if has_frac:
            lines.extend(
                [
                    f"| # | Center ({sig.x_axis.unit}) | Height ({sig.y_axis.unit}) | FWHM ({sig.x_axis.unit}) | Area | Area % | Model | $R^2$ |",
                    "| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
                ]
            )
            for i, pk in enumerate(ir.peaks, start=1):
                frac_str = (
                    f"{pk.area_fraction * 100.0:.2f}%" if pk.area_fraction is not None else "—"
                )
                lines.append(
                    f"| {i} | {_fmt_num(pk.center, 3)} | {_fmt_num(pk.height, 4)} | "
                    f"{_fmt_num(pk.fwhm, 3)} | {_fmt_num(pk.area, 3)} | {frac_str} | "
                    f"`{pk.model}` | {_fmt_num(pk.r_squared, 5)} |"
                )
        else:
            lines.extend(
                [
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
                f"| Color Rendering Index ($R_a$ / $R_9$) | {f'{c.cri_ra:.1f} / {c.cri_r9:.1f}' if c.cri_ra is not None and c.cri_r9 is not None else 'N/A'} |",
                f"| Luminous Efficacy of Radiation (LER) | {f'{c.ler_lm_per_w:.1f} lm/W' if c.ler_lm_per_w is not None else 'N/A'} |",
                f"| Excitation Purity ($p_e$) | {f'{c.excitation_purity * 100.0:.2f}%' if c.excitation_purity is not None else 'N/A'} |",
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

    if ir.beam is not None:
        bm = ir.beam
        u = bm.unit
        lines.extend(
            [
                "",
                "## 2D Gaussian Laser Beam Profile",
                "",
                "| Metric | Value |",
                "| --- | ---: |",
                f"| Centroid $(x_0, y_0)$ | ({bm.centroid_x:.3f}, {bm.centroid_y:.3f}) {u} |",
                f"| $1/e^2$ Diameter (Major × Minor) | {bm.width_1e2_major:.3f} × {bm.width_1e2_minor:.3f} {u} |",
                f"| FWHM (Major × Minor) | {bm.fwhm_major:.3f} × {bm.fwhm_minor:.3f} {u} |",
                f"| Ellipticity | {bm.ellipticity:.4f} |",
                f"| Orientation Angle | {bm.angle_deg:+.2f}° |",
                f"| Peak Intensity / Background | {bm.peak_intensity:.3f} / {bm.background:.3f} |",
                f"| 2D Fit $R^2$ | {bm.r_squared:.5f} |",
            ]
        )

    if ir.thin_film is not None:
        tf = ir.thin_film
        lines.extend(
            [
                "",
                "## Thin-Film TMM Thickness Fit",
                "",
                "| Metric | Value |",
                "| --- | ---: |",
                f"| Optical Channel | `{tf.mode}` |",
                f"| Fitted Thickness | {tf.thickness_nm:.2f} nm |",
                f"| Dispersion Model | `{tf.dispersion_model}`{f' ({tf.material_preset})' if tf.material_preset else ''} |",
                f"| Film / Substrate Index ($n$) | {tf.refractive_index_film:.4f} / {tf.refractive_index_substrate:.4f} |",
                f"| Angle of Incidence | {tf.angle_deg:.2f}° |",
                f"| RMSE / $R^2$ | {tf.rmse:.5f} / {tf.r_squared:.5f} |",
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
