"""Clean publication-style pure-SVG figure renderer (zero mandatory plot dependencies)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from html import escape
from pathlib import Path

from ..errors import AnalysisNotApplicableError, DependencyMissingError
from ..schema import OpticsIR

# Okabe-Ito inspired colorblind-safe publication palette for multi-spectrum overlays
_OVERLAY_PALETTE: tuple[str, ...] = (
    "#1d4ed8",
    "#dc2626",
    "#059669",
    "#d97706",
    "#7c3aed",
    "#0891b2",
    "#db2777",
    "#475569",
)

# CIE 1931 2-deg spectral locus horseshoe coordinates (wavelength_nm, x, y)
_CIE_HORSESHOE_XY: tuple[tuple[int, float, float], ...] = (
    (380, 0.1741, 0.0050),
    (420, 0.1714, 0.0051),
    (450, 0.1566, 0.0177),
    (470, 0.1241, 0.0578),
    (480, 0.0913, 0.1327),
    (490, 0.0454, 0.2950),
    (500, 0.0082, 0.5384),
    (510, 0.0139, 0.7502),
    (520, 0.0743, 0.8338),
    (530, 0.1547, 0.8059),
    (540, 0.2296, 0.7543),
    (550, 0.3016, 0.6923),
    (560, 0.3731, 0.6245),
    (570, 0.4441, 0.5547),
    (580, 0.5125, 0.4866),
    (590, 0.5752, 0.4242),
    (600, 0.6270, 0.3725),
    (610, 0.6658, 0.3340),
    (620, 0.6915, 0.3083),
    (640, 0.7190, 0.2809),
    (670, 0.7320, 0.2680),
    (700, 0.7347, 0.2653),
)

# Planckian locus points (T_K, x, y)
_PLANCKIAN_LOCUS_XY: tuple[tuple[int, float, float], ...] = (
    (2000, 0.5267, 0.4133),
    (2500, 0.4770, 0.4137),
    (3000, 0.4369, 0.4041),
    (4000, 0.3804, 0.3768),
    (5000, 0.3451, 0.3516),
    (6500, 0.3135, 0.3237),
    (8000, 0.2952, 0.3048),
    (12000, 0.2720, 0.2780),
    (20000, 0.2565, 0.2591),
)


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


def _eval_peak_component(pk: object, x_val: float) -> float:
    """Evaluate a single fitted peak line-shape at x_val using pure stdlib math."""
    model = getattr(pk, "model", "none")
    center = float(getattr(pk, "center", 0.0))
    height = float(getattr(pk, "height", 0.0))
    sigma = getattr(pk, "sigma", None)
    gamma = getattr(pk, "gamma", None)
    fwhm = getattr(pk, "fwhm", None)
    dx = x_val - center

    if model == "gaussian":
        s = float(sigma) if sigma else (float(fwhm) / 2.354820045 if fwhm else 1.0)
        return height * math.exp(-0.5 * (dx / max(s, 1e-12)) ** 2)
    if model == "lorentzian":
        g = float(gamma) if gamma else (float(fwhm) / 2.0 if fwhm else 1.0)
        return height * (g * g) / (dx * dx + g * g)
    if model == "voigt":
        # Thompson-Cox-Hastings pseudo-Voigt mixing approximation (pure stdlib)
        fg = 2.354820045 * float(sigma) if sigma else (0.5 * float(fwhm) if fwhm else 1.0)
        fl = 2.0 * float(gamma) if gamma else (0.5 * float(fwhm) if fwhm else 1.0)
        f_tot = (
            fg**5
            + 2.69269 * fg**4 * fl
            + 2.42843 * fg**3 * fl**2
            + 4.47163 * fg**2 * fl**3
            + 0.07842 * fg * fl**4
            + fl**5
        ) ** 0.2
        ratio = fl / max(f_tot, 1e-12)
        eta = min(max(1.36603 * ratio - 0.47719 * ratio**2 + 0.11116 * ratio**3, 0.0), 1.0)
        half_f = max(0.5 * f_tot, 1e-12)
        g_part = math.exp(-math.log(2.0) * (dx / half_f) ** 2)
        l_part = 1.0 / (1.0 + (dx / half_f) ** 2)
        return height * (eta * l_part + (1.0 - eta) * g_part)
    return 0.0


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
    same_axes_units = (
        ir.raw is not None
        and ir.raw.x_axis.unit == sig.x_axis.unit
        and ir.raw.y_axis.unit == sig.y_axis.unit
        and ir.raw.y_axis.label == sig.y_axis.label
    )

    margin_l, margin_r, margin_t, margin_b = 84, 34, 54, 66
    plot_w = max(width - margin_l - margin_r, 120)
    plot_h = max(height - margin_t - margin_b, 120)

    x_vals = sig.x
    y_vals = sig.y

    all_x = list(x_vals)
    all_y = list(y_vals)
    x_min, x_max = min(all_x), max(all_x)
    if show_raw and has_processed and same_axes_units:
        all_y.extend(yv for xv, yv in zip(ir.raw.x, ir.raw.y, strict=True) if x_min <= xv <= x_max)
    if show_baseline and ir.baseline is not None:
        all_y.extend(ir.baseline)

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
    if show_raw and has_processed and same_axes_units:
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

    # Overlay deconvolved sub-peak components and composite envelope when present
    if show_peaks and ir.deconvolution is not None and ir.peaks:
        dec = ir.deconvolution
        d_lo, d_hi = dec.x_range
        comp_xs = tuple(v for v in x_vals if d_lo <= v <= d_hi)
        if len(comp_xs) >= 4:
            sub_palette = ("#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#8B5CF6", "#D55E00")
            comp_sum = [dec.offset] * len(comp_xs)
            for idx_c, pk in enumerate(ir.peaks[:8]):
                col = sub_palette[idx_c % len(sub_palette)]
                ys_sub: list[float] = []
                for j, xv in enumerate(comp_xs):
                    val = _eval_peak_component(pk, xv)
                    comp_sum[j] += val
                    ys_sub.append(dec.offset + val)
                pts_sub = build_polyline(comp_xs, tuple(ys_sub))
                parts.append(
                    f'  <polyline fill="none" stroke="{col}" stroke-width="1.35" '
                    f'stroke-dasharray="5,3" stroke-opacity="0.88" points="{pts_sub}"/>'
                )
            pts_env = build_polyline(comp_xs, tuple(comp_sum))
            parts.append(
                f'  <polyline fill="none" stroke="#dc2626" stroke-width="1.7" '
                f'stroke-opacity="0.92" points="{pts_env}"/>'
            )
            legend_items.append(("Deconv Fit", "#dc2626", ""))
            legend_items.append(
                (f"Sub-peaks ({len(ir.peaks)})", "#009E73", 'stroke-dasharray="5,3"')
            )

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

    # Optional physics badge (Deconvolution / CIE / Bandgap)
    badge_lines: list[str] = []
    if ir.deconvolution is not None:
        d = ir.deconvolution
        badge_lines.append(
            f"Deconv ({d.component_count} {d.model}): R²={d.r_squared:.4f} | RMSE={d.rmse:.3g}"
        )
    if ir.colorimetry is not None:
        c = ir.colorimetry
        cct = f" | CCT {c.cct_k:.0f} K" if c.cct_k is not None else ""
        cri = f" | Ra {c.cri_ra:.1f}" if c.cri_ra is not None else ""
        ler = f" | LER {c.ler_lm_per_w:.0f} lm/W" if c.ler_lm_per_w is not None else ""
        badge_lines.append(f"CIE ({c.cie_x:.4f}, {c.cie_y:.4f}){cct}{cri}{ler}")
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


def render_cie_diagram_svg(
    ir: OpticsIR,
    *,
    width: int = 420,
    height: int = 420,
    title: str | None = None,
) -> str:
    """Render a standalone CIE 1931 (x, y) chromaticity horseshoe diagram with Planckian locus."""
    margin_l, margin_r, margin_t, margin_b = 54, 24, 42, 48
    plot_w = max(width - margin_l - margin_r, 120)
    plot_h = max(height - margin_t - margin_b, 120)
    x_max_axis, y_max_axis = 0.8, 0.9

    def mx(val: float) -> float:
        return margin_l + (val / x_max_axis) * plot_w

    def my(val: float) -> float:
        return margin_t + plot_h - (val / y_max_axis) * plot_h

    plot_title = title or f"CIE 1931 Chromaticity — {ir.source.file_name}"
    locus_pts = " ".join(f"{mx(x):.2f},{my(y):.2f}" for _, x, y in _CIE_HORSESHOE_XY)
    planck_pts = " ".join(f"{mx(x):.2f},{my(y):.2f}" for _, x, y in _PLANCKIAN_LOCUS_XY)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(plot_title)}">',
        "<defs>",
        '  <linearGradient id="cie-bg" x1="0" y1="1" x2="1" y2="0">',
        '    <stop offset="0%" stop-color="#4f46e5" stop-opacity="0.22"/>',
        '    <stop offset="45%" stop-color="#10b981" stop-opacity="0.22"/>',
        '    <stop offset="100%" stop-color="#ef4444" stop-opacity="0.22"/>',
        "  </linearGradient>",
        "</defs>",
        "<style>",
        "  text { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; fill: #1e293b; }",
        "  .title { font-size: 13px; font-weight: 600; }",
        "  .tick { font-size: 10px; fill: #64748b; }",
        "  .wl { font-size: 9px; fill: #475569; }",
        "  .grid { stroke: #e2e8f0; stroke-width: 1; }",
        "</style>",
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text class="title" x="{margin_l}" y="26">{escape(plot_title)}</text>',
    ]

    for step in range(9):
        xv = step * 0.1
        px = mx(xv)
        parts.append(
            f'<line class="grid" x1="{px:.2f}" y1="{margin_t}" x2="{px:.2f}" y2="{margin_t + plot_h}"/>'
        )
        parts.append(
            f'<text class="tick" x="{px:.2f}" y="{margin_t + plot_h + 15}" text-anchor="middle">{xv:.1f}</text>'
        )
    for step in range(10):
        yv = step * 0.1
        py = my(yv)
        parts.append(
            f'<line class="grid" x1="{margin_l}" y1="{py:.2f}" x2="{margin_l + plot_w}" y2="{py:.2f}"/>'
        )
        parts.append(
            f'<text class="tick" x="{margin_l - 8}" y="{py + 3:.2f}" text-anchor="end">{yv:.1f}</text>'
        )

    # Horseshoe polygon & Planckian locus
    parts.append(
        f'<polygon points="{locus_pts}" fill="url(#cie-bg)" stroke="#334155" stroke-width="1.6" stroke-linejoin="round"/>'
    )
    parts.append(
        f'<polyline fill="none" stroke="#64748b" stroke-width="1.3" stroke-dasharray="4,3" points="{planck_pts}"/>'
    )

    # Wavelength tick callouts on locus
    for wl_nm, lx, ly in _CIE_HORSESHOE_XY:
        if wl_nm in (450, 490, 520, 560, 600, 700):
            dx = -12 if lx < 0.25 else 8
            dy = -6 if ly > 0.5 else 10
            parts.append(f'<circle cx="{mx(lx):.2f}" cy="{my(ly):.2f}" r="2" fill="#475569"/>')
            parts.append(
                f'<text class="wl" x="{mx(lx) + dx:.1f}" y="{my(ly) + dy:.1f}">{wl_nm}</text>'
            )

    # D65 white point reference
    d65x, d65y = mx(0.3127), my(0.3290)
    parts.append(
        f'<line x1="{d65x - 5:.2f}" y1="{d65y:.2f}" x2="{d65x + 5:.2f}" y2="{d65y:.2f}" stroke="#0f172a" stroke-width="1"/>'
    )
    parts.append(
        f'<line x1="{d65x:.2f}" y1="{d65y - 5:.2f}" x2="{d65x:.2f}" y2="{d65y + 5:.2f}" stroke="#0f172a" stroke-width="1"/>'
    )

    # Measured chromaticity point
    if ir.colorimetry is not None:
        c = ir.colorimetry
        cx, cy = mx(c.cie_x), my(c.cie_y)
        parts.append(
            f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="5.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.8"/>'
        )
        lbl = f"({c.cie_x:.4f}, {c.cie_y:.4f})"
        if c.cct_k is not None:
            lbl += f" · {c.cct_k:.0f} K"
        parts.append(
            f'<text class="wl" x="{min(cx + 9, width - 125):.1f}" y="{max(cy - 8, margin_t + 14):.1f}" '
            f'font-weight="600" fill="#b91c1c">{escape(lbl)}</text>'
        )

    parts.append(
        f'<rect x="{margin_l}" y="{margin_t}" width="{plot_w}" height="{plot_h}" fill="none" stroke="#334155" stroke-width="1.2"/>'
    )
    parts.append(
        f'<text class="tick" x="{margin_l + plot_w / 2:.1f}" y="{height - 10}" text-anchor="middle">CIE x</text>'
    )
    parts.append(
        f'<text class="tick" transform="translate(16, {margin_t + plot_h / 2:.1f}) rotate(-90)" text-anchor="middle">CIE y</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_overlay_svg(
    irs: Sequence[OpticsIR],
    *,
    width: int = 920,
    height: int = 520,
    title: str = "Lumio Multi-Spectrum Comparison",
) -> str:
    """Render multiple 1D ``OpticsIR`` spectra overlaid in one publication-grade vector SVG."""
    valid_irs = [ir for ir in irs if ir.modality != "beam_image_2d" and ir.raw is not None]
    if not valid_irs:
        raise AnalysisNotApplicableError(
            "Multi-spectrum overlay SVG requires at least one 1D spectral OpticsIR.",
            hint="Upload or pass 1D spectral files rather than 2D beam profile images.",
        )

    margin_l, margin_r, margin_t, margin_b = 84, 34, 54, 66
    plot_w = max(width - margin_l - margin_r, 120)
    plot_h = max(height - margin_t - margin_b, 120)

    all_x = [v for ir in valid_irs for v in ir.active_signal.x]
    all_y = [v for ir in valid_irs for v in ir.active_signal.y]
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

    x_ticks = _nice_ticks(x_min, x_max, count=7)
    y_ticks = _nice_ticks(y_lo, y_hi, count=6)
    first_sig = valid_irs[0].active_signal

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        "<defs>",
        f'  <clipPath id="overlay-area"><rect x="{margin_l}" y="{margin_t}" '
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
        "</style>",
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text class="title" x="{margin_l}" y="30">{escape(title)}</text>',
    ]

    for xt in x_ticks:
        px = map_x(xt)
        parts.append(
            f'<line class="grid" x1="{px:.2f}" y1="{margin_t}" x2="{px:.2f}" y2="{margin_t + plot_h}"/>'
        )
        parts.append(
            f'<text class="tick" x="{px:.2f}" y="{margin_t + plot_h + 20}" text-anchor="middle">{escape(_fmt_tick(xt))}</text>'
        )
    for yt in y_ticks:
        py = map_y(yt)
        parts.append(
            f'<line class="grid" x1="{margin_l}" y1="{py:.2f}" x2="{margin_l + plot_w}" y2="{py:.2f}"/>'
        )
        parts.append(
            f'<text class="tick" x="{margin_l - 9}" y="{py + 4:.2f}" text-anchor="end">{escape(_fmt_tick(yt))}</text>'
        )

    parts.append('<g clip-path="url(#overlay-area)">')
    for idx, ir in enumerate(valid_irs):
        sig = ir.active_signal
        color = _OVERLAY_PALETTE[idx % len(_OVERLAY_PALETTE)]
        idxs = _downsample_indices(len(sig.x))
        pts = " ".join(f"{map_x(sig.x[i]):.2f},{map_y(sig.y[i]):.2f}" for i in idxs)
        parts.append(
            f'  <polyline fill="none" stroke="{color}" stroke-width="1.8" points="{pts}"/>'
        )
    parts.append("</g>")

    parts.append(
        f'<rect class="frame" x="{margin_l}" y="{margin_t}" width="{plot_w}" height="{plot_h}"/>'
    )
    parts.append(
        f'<text class="axis-label" x="{margin_l + plot_w / 2:.2f}" y="{height - 16}" '
        f'text-anchor="middle">{escape(first_sig.x_axis.label)} ({escape(first_sig.x_axis.unit)})</text>'
    )
    parts.append(
        f'<text class="axis-label" transform="translate(22, {margin_t + plot_h / 2:.2f}) rotate(-90)" '
        f'text-anchor="middle">{escape(first_sig.y_axis.label)} ({escape(first_sig.y_axis.unit)})</text>'
    )

    # Legend box
    max_lbl = max(len(ir.source.file_name) for ir in valid_irs)
    box_w = min(260.0, max(130.0, max_lbl * 6.8 + 42.0))
    lx = margin_l + plot_w - box_w - 8.0
    ly = margin_t + 16.0
    box_h = 18 * len(valid_irs) + 10
    parts.append(
        f'<rect x="{lx - 8:.1f}" y="{ly - 12:.1f}" width="{box_w:.1f}" height="{box_h}" rx="4" '
        f'fill="#ffffff" fill-opacity="0.92" stroke="#cbd5e1" stroke-width="1"/>'
    )
    for idx, ir in enumerate(valid_irs):
        color = _OVERLAY_PALETTE[idx % len(_OVERLAY_PALETTE)]
        row_y = ly + idx * 18
        parts.append(
            f'<line x1="{lx:.1f}" y1="{row_y}" x2="{lx + 20:.1f}" y2="{row_y}" stroke="{color}" stroke-width="2.2"/>'
        )
        parts.append(
            f'<text class="legend" x="{lx + 26:.1f}" y="{row_y + 4}">{escape(ir.source.file_name)}</text>'
        )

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
            hint='Install the optional plot extra: pip install "lumio-optics[plot]"',
        ) from exc

    if ir.modality == "beam_image_2d" or ir.raw is None:
        raise AnalysisNotApplicableError(
            "save_matplotlib_figure supports 1D spectral OpticsIR measurements.",
            hint="Export 2D beam profile images as SVG or HTML report instead.",
        )
    sig = ir.active_signal
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(8.5, 4.8), dpi=dpi)
    if (
        ir.processed is not None
        and ir.raw.x_axis.unit == sig.x_axis.unit
        and ir.raw.y_axis.unit == sig.y_axis.unit
        and ir.raw.y_axis.label == sig.y_axis.label
    ):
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
    "render_cie_diagram_svg",
    "render_overlay_svg",
    "render_svg",
    "save_matplotlib_figure",
]
