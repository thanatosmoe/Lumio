"""Clean publication-style pure-SVG figure renderer (zero mandatory plot dependencies)."""

from __future__ import annotations

import math
from html import escape
from pathlib import Path

from ..errors import DependencyMissingError
from ..schema import OpticsIR


def _nice_ticks(vmin: float, vmax: float, count: int = 6) -> list[float]:
    if not (math.isfinite(vmin) and math.isfinite(vmax)):
        return [0.0, 1.0]
    span = vmax - vmin
    if span <= 0.0:
        return [vmin]
    raw_step = span / max(count - 1, 1)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.5:
        step = 1.0 * mag
    elif norm <= 3.0:
        step = 2.0 * mag
    elif norm <= 7.0:
        step = 5.0 * mag
    else:
        step = 10.0 * mag

    start = math.ceil(vmin / step - 1e-9) * step
    ticks: list[float] = []
    val = start
    while val <= vmax + 1e-9 * step and len(ticks) < 20:
        ticks.append(0.0 if abs(val) < 1e-12 * step else val)
        val += step
    return ticks or [vmin, vmax]


def _fmt_tick(v: float) -> str:
    if abs(v) >= 1e5 or (0 < abs(v) < 1e-3):
        return f"{v:.2e}"
    return f"{v:.4g}"


def _downsample_indices(n: int, max_points: int = 1600) -> list[int]:
    if n <= max_points:
        return list(range(n))
    step = (n - 1) / (max_points - 1)
    return [min(n - 1, round(i * step)) for i in range(max_points)]


def _viridis_rgb(t: float) -> str:
    """Compact 5-stop Viridis-like perceptual colormap for 2D beam profile SVG heatmaps."""
    stops = (
        (0.00, (68, 1, 84)),
        (0.25, (59, 82, 139)),
        (0.50, (33, 145, 140)),
        (0.75, (94, 201, 98)),
        (1.00, (253, 231, 37)),
    )
    t_c = max(0.0, min(1.0, t))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t0 <= t_c <= t1:
            f = (t_c - t0) / max(t1 - t0, 1e-12)
            r = round(c0[0] + f * (c1[0] - c0[0]))
            g = round(c0[1] + f * (c1[1] - c0[1]))
            b = round(c0[2] + f * (c1[2] - c0[2]))
            return f"#{r:02x}{g:02x}{b:02x}"
    return "#fde725"


def _render_beam_svg(ir: OpticsIR, *, width: int, height: int, title: str | None) -> str:
    bi = ir.beam_image
    assert bi is not None
    plot_title = title or f"{ir.source.file_name} — 2D Beam Profile ({bi.width}x{bi.height})"

    # Downsample grid to at most 48x48 vector cells for compact, crisp SVG rendering
    grid_w = min(bi.width, 48)
    grid_h = min(bi.height, 48)
    v_min, v_max = bi.min_val, bi.max_val
    span = max(v_max - v_min, 1e-12)

    margin_l, margin_t, margin_b = 64, 54, 48
    avail_w = max(width - margin_l - 220, 180)
    avail_h = max(height - margin_t - margin_b, 180)
    aspect = bi.width / max(bi.height, 1)
    if avail_w / avail_h > aspect:
        box_h = avail_h
        box_w = box_h * aspect
    else:
        box_w = avail_w
        box_h = box_w / aspect

    cell_w = box_w / grid_w
    cell_h = box_h / grid_h

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(plot_title)}">',
        "<style>",
        "  text { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; fill: #1e293b; }",
        "  .title { font-size: 16px; font-weight: 600; }",
        "  .meta { font-size: 12px; fill: #334155; }",
        "  .label { font-size: 11px; fill: #64748b; }",
        "</style>",
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text class="title" x="{margin_l}" y="32">{escape(plot_title)}</text>',
    ]

    for gy in range(grid_h):
        sy = min(bi.height - 1, int((gy + 0.5) * bi.height / grid_h))
        row = bi.pixels[sy]
        y_pos = margin_t + gy * cell_h
        for gx in range(grid_w):
            sx = min(bi.width - 1, int((gx + 0.5) * bi.width / grid_w))
            color = _viridis_rgb((row[sx] - v_min) / span)
            x_pos = margin_l + gx * cell_w
            parts.append(
                f'<rect x="{x_pos:.2f}" y="{y_pos:.2f}" width="{cell_w + 0.4:.2f}" '
                f'height="{cell_h + 0.4:.2f}" fill="{color}"/>'
            )

    # Overlay fitted 1/e^2 ellipse if beam metrics exist
    if ir.beam is not None:
        bm = ir.beam
        scale = bm.pixel_size_um if bm.pixel_size_um is not None else 1.0
        cx_px = bm.centroid_x / scale
        cy_px = bm.centroid_y / scale
        rx_px = 0.5 * bm.width_1e2_major / scale
        ry_px = 0.5 * bm.width_1e2_minor / scale
        ecx = margin_l + (cx_px / bi.width) * box_w
        ecy = margin_t + (cy_px / bi.height) * box_h
        erx = (rx_px / bi.width) * box_w
        ery = (ry_px / bi.height) * box_h
        parts.append(
            f'<ellipse cx="{ecx:.2f}" cy="{ecy:.2f}" rx="{erx:.2f}" ry="{ery:.2f}" '
            f'transform="rotate({bm.angle_deg:.2f} {ecx:.2f} {ecy:.2f})" '
            f'fill="none" stroke="#ffffff" stroke-width="2" stroke-dasharray="5,3"/>'
        )
        parts.append(
            f'<circle cx="{ecx:.2f}" cy="{ecy:.2f}" r="3.5" fill="#ef4444" stroke="#ffffff" stroke-width="1.2"/>'
        )

    parts.append(
        f'<rect x="{margin_l}" y="{margin_t}" width="{box_w:.2f}" height="{box_h:.2f}" '
        f'fill="none" stroke="#334155" stroke-width="1.25"/>'
    )

    # Side metrics readout
    sx_info = margin_l + box_w + 26
    sy_info = margin_t + 20
    info_lines = [
        f"Frame: {bi.width} x {bi.height} px",
        f"Range: [{v_min:.2f}, {v_max:.2f}]",
    ]
    if ir.beam is not None:
        bm = ir.beam
        info_lines.extend(
            [
                f"1/e² Major: {bm.width_1e2_major:.2f} {bm.unit}",
                f"1/e² Minor: {bm.width_1e2_minor:.2f} {bm.unit}",
                f"FWHM: {bm.fwhm_major:.2f} x {bm.fwhm_minor:.2f} {bm.unit}",
                f"Ellipticity: {bm.ellipticity:.3f}",
                f"Angle: {bm.angle_deg:+.1f} deg",
                f"Fit R²: {bm.r_squared:.4f}",
            ]
        )
    for i, ln in enumerate(info_lines):
        parts.append(
            f'<text class="meta" x="{sx_info:.1f}" y="{sy_info + i * 22:.1f}">{escape(ln)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_svg(
    ir: OpticsIR,
    *,
    width: int = 900,
    height: int = 520,
    title: str | None = None,
    show_raw: bool = True,
    show_baseline: bool = True,
    show_peaks: bool = True,
) -> str:
    """Render a publication-grade vector SVG spectrum or 2D beam profile plot."""
    if ir.modality == "beam_image_2d" and ir.beam_image is not None:
        return _render_beam_svg(ir, width=width, height=height, title=title)
    sig = ir.active_signal
    has_processed = ir.processed is not None
    same_x_unit = ir.raw is not None and ir.raw.x_axis.unit == sig.x_axis.unit

    margin_l, margin_r, margin_t, margin_b = 84, 34, 54, 66
    plot_w = max(width - margin_l - margin_r, 120)
    plot_h = max(height - margin_t - margin_b, 120)

    x_vals = sig.x
    y_vals = sig.y

    all_x = list(x_vals)
    all_y = list(y_vals)
    if show_raw and has_processed and same_x_unit:
        all_y.extend(ir.raw.y)
    if show_baseline and ir.baseline is not None:
        all_y.extend(ir.baseline)

    x_min, x_max = min(all_x), max(all_x)
    y_min, y_max = min(all_y), max(all_y)
    if x_max <= x_min:
        x_min, x_max = x_min - 1.0, x_max + 1.0
    y_pad = 0.08 * (y_max - y_min) if y_max > y_min else 1.0
    y_lo, y_hi = y_min - 0.04 * (y_max - y_min), y_max + y_pad
    if y_hi <= y_lo:
        y_lo, y_hi = y_min - 1.0, y_max + 1.0

    def map_x(val: float) -> float:
        return margin_l + (val - x_min) / (x_max - x_min) * plot_w

    def map_y(val: float) -> float:
        return margin_t + plot_h - (val - y_lo) / (y_hi - y_lo) * plot_h

    def build_polyline(xs: tuple[float, ...], ys: tuple[float, ...]) -> str:
        idxs = _downsample_indices(len(xs))
        return " ".join(f"{map_x(xs[i]):.2f},{map_y(ys[i]):.2f}" for i in idxs)

    plot_title = title or f"{ir.source.file_name} ({ir.source.reader})"
    x_ticks = _nice_ticks(x_min, x_max, count=7)
    y_ticks = _nice_ticks(y_lo, y_hi, count=6)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(plot_title)}">',
        "<defs>",
        f'  <clipPath id="plot-area"><rect x="{margin_l}" y="{margin_t}" '
        f'width="{plot_w}" height="{plot_h}"/></clipPath>',
        "</defs>",
        "<style>",
        "  text { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; fill: #1e293b; }",
        "  .title { font-size: 16px; font-weight: 600; }",
        "  .axis-label { font-size: 13px; font-weight: 500; fill: #334155; }",
        "  .tick { font-size: 11px; fill: #475569; }",
        "  .grid { stroke: #e2e8f0; stroke-width: 1; }",
        "  .frame { stroke: #334155; stroke-width: 1.25; fill: none; }",
        "  .legend { font-size: 11px; fill: #334155; }",
        "  .peak-label { font-size: 10px; font-weight: 600; fill: #b91c1c; }",
        "  .badge { font-size: 11px; fill: #0f172a; }",
        "</style>",
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text class="title" x="{margin_l}" y="30">{escape(plot_title)}</text>',
    ]

    # Grid & ticks
    for xt in x_ticks:
        px = map_x(xt)
        parts.append(
            f'<line class="grid" x1="{px:.2f}" y1="{margin_t}" x2="{px:.2f}" y2="{margin_t + plot_h}"/>'
        )
        parts.append(
            f'<line stroke="#334155" stroke-width="1" x1="{px:.2f}" y1="{margin_t + plot_h}" '
            f'x2="{px:.2f}" y2="{margin_t + plot_h + 5}"/>'
        )
        parts.append(
            f'<text class="tick" x="{px:.2f}" y="{margin_t + plot_h + 20}" text-anchor="middle">'
            f"{escape(_fmt_tick(xt))}</text>"
        )

    for yt in y_ticks:
        py = map_y(yt)
        parts.append(
            f'<line class="grid" x1="{margin_l}" y1="{py:.2f}" x2="{margin_l + plot_w}" y2="{py:.2f}"/>'
        )
        parts.append(
            f'<line stroke="#334155" stroke-width="1" x1="{margin_l - 5}" y1="{py:.2f}" '
            f'x2="{margin_l}" y2="{py:.2f}"/>'
        )
        parts.append(
            f'<text class="tick" x="{margin_l - 9}" y="{py + 4:.2f}" text-anchor="end">'
            f"{escape(_fmt_tick(yt))}</text>"
        )

    # Curves inside clip path
    parts.append('<g clip-path="url(#plot-area)">')

    legend_items: list[tuple[str, str, str]] = []
    if show_raw and has_processed and same_x_unit:
        pts_raw = build_polyline(ir.raw.x, ir.raw.y)
        parts.append(
            f'  <polyline fill="none" stroke="#94a3b8" stroke-width="1.3" stroke-opacity="0.75" '
            f'points="{pts_raw}"/>'
        )
        legend_items.append(("Raw", "#94a3b8", ""))

    if show_baseline and ir.baseline is not None:
        pts_base = build_polyline(sig.x, ir.baseline)
        parts.append(
            f'  <polyline fill="none" stroke="#d97706" stroke-width="1.4" stroke-dasharray="6,4" '
            f'points="{pts_base}"/>'
        )
        legend_items.append(("Baseline", "#d97706", 'stroke-dasharray="6,4"'))

    pts_main = build_polyline(x_vals, y_vals)
    main_label = "Processed" if has_processed else "Spectrum"
    parts.append(
        f'  <polyline fill="none" stroke="#1d4ed8" stroke-width="1.8" points="{pts_main}"/>'
    )
    legend_items.append((main_label, "#1d4ed8", ""))

    if show_peaks and ir.peaks:
        for pk in ir.peaks[:12]:
            px = map_x(pk.center)
            # Find y value near peak apex for visual marker
            y_val = y_vals[pk.index] if 0 <= pk.index < len(y_vals) else pk.height
            py = map_y(y_val)
            parts.append(
                f'  <line stroke="#ef4444" stroke-width="1" stroke-dasharray="3,3" '
                f'x1="{px:.2f}" y1="{py:.2f}" x2="{px:.2f}" y2="{margin_t + plot_h}"/>'
            )
            parts.append(
                f'  <circle cx="{px:.2f}" cy="{py:.2f}" r="3.5" fill="#ef4444" stroke="#ffffff" stroke-width="1"/>'
            )
            label_y = max(margin_t + 14.0, py - 9.0)
            parts.append(
                f'  <text class="peak-label" x="{px:.2f}" y="{label_y:.2f}" text-anchor="middle">'
                f"{pk.center:.1f}</text>"
            )

    parts.append("</g>")

    # Plot border
    parts.append(
        f'<rect class="frame" x="{margin_l}" y="{margin_t}" width="{plot_w}" height="{plot_h}"/>'
    )

    # Axis titles
    x_title = f"{sig.x_axis.label} ({sig.x_axis.unit})"
    y_title = f"{sig.y_axis.label} ({sig.y_axis.unit})"
    parts.append(
        f'<text class="axis-label" x="{margin_l + plot_w / 2:.2f}" y="{height - 16}" '
        f'text-anchor="middle">{escape(x_title)}</text>'
    )
    parts.append(
        f'<text class="axis-label" transform="translate(22, {margin_t + plot_h / 2:.2f}) rotate(-90)" '
        f'text-anchor="middle">{escape(y_title)}</text>'
    )

    # Legend (top-right inside plot)
    if legend_items:
        lx = margin_l + plot_w - 130
        ly = margin_t + 16
        box_h = 18 * len(legend_items) + 10
        parts.append(
            f'<rect x="{lx - 10}" y="{ly - 12}" width="128" height="{box_h}" rx="4" '
            f'fill="#ffffff" fill-opacity="0.9" stroke="#cbd5e1" stroke-width="1"/>'
        )
        for i, (lbl, color, dash) in enumerate(legend_items):
            row_y = ly + i * 18
            parts.append(
                f'<line x1="{lx}" y1="{row_y}" x2="{lx + 22}" y2="{row_y}" '
                f'stroke="{color}" stroke-width="2" {dash}/>'
            )
            parts.append(f'<text class="legend" x="{lx + 28}" y="{row_y + 4}">{escape(lbl)}</text>')

    # Optional physics badge (CIE / Bandgap)
    badge_lines: list[str] = []
    if ir.colorimetry is not None:
        c = ir.colorimetry
        cct = f" | CCT {c.cct_k:.0f} K" if c.cct_k is not None else ""
        badge_lines.append(f"CIE ({c.cie_x:.4f}, {c.cie_y:.4f}){cct}")
    if ir.bandgap is not None:
        bg = ir.bandgap
        badge_lines.append(f"Tauc Eg = {bg.eg_ev:.3f} eV (R²={bg.r_squared:.4f})")

    if badge_lines:
        bx = margin_l + 14
        by = margin_t + 20
        bw = max(len(ln) for ln in badge_lines) * 6.8 + 18
        bh = 18 * len(badge_lines) + 10
        parts.append(
            f'<rect x="{bx - 8}" y="{by - 14}" width="{bw:.1f}" height="{bh}" rx="4" '
            f'fill="#f8fafc" fill-opacity="0.92" stroke="#cbd5e1" stroke-width="1"/>'
        )
        for i, line in enumerate(badge_lines):
            parts.append(f'<text class="badge" x="{bx}" y="{by + i * 18}">{escape(line)}</text>')

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def save_matplotlib_figure(ir: OpticsIR, output_path: Path | str, *, dpi: int = 200) -> Path:
    """Optional matplotlib renderer for raster PNG/PDF export (lazy-imported only on call)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise DependencyMissingError(
            "Matplotlib is required for raster PNG/PDF export.",
            hint='Install the optional plot extra: uv pip install "lumio[plot]"',
        ) from exc

    sig = ir.active_signal
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(8.5, 4.8), dpi=dpi)
    if ir.processed is not None and ir.raw.x_axis.unit == sig.x_axis.unit:
        ax.plot(ir.raw.x, ir.raw.y, color="#94a3b8", lw=1.1, alpha=0.75, label="Raw")
    if ir.baseline is not None:
        ax.plot(sig.x, ir.baseline, color="#d97706", lw=1.2, ls="--", label="Baseline")
    ax.plot(
        sig.x,
        sig.y,
        color="#1d4ed8",
        lw=1.6,
        label="Processed" if ir.processed is not None else "Spectrum",
    )
    if ir.peaks:
        px = [p.center for p in ir.peaks[:12]]
        py = [sig.y[p.index] if 0 <= p.index < len(sig.y) else p.height for p in ir.peaks[:12]]
        ax.scatter(px, py, color="#ef4444", s=24, zorder=5, label="Peaks")

    ax.set_xlabel(f"{sig.x_axis.label} ({sig.x_axis.unit})")
    ax.set_ylabel(f"{sig.y_axis.label} ({sig.y_axis.unit})")
    ax.set_title(f"{ir.source.file_name} ({ir.source.reader})")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True)
    fig.tight_layout()
    fig.savefig(out, dpi=dpi)
    plt.close(fig)
    return out


__all__ = [
    "render_svg",
    "save_matplotlib_figure",
]
