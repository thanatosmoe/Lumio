"""Self-contained offline HTML laboratory analysis report renderer (zero external CDN)."""

from __future__ import annotations

from html import escape

from ..schema import OpticsIR
from .latex import render_latex
from .svg import render_cie_diagram_svg, render_svg


def _kpi_card(label: str, value: str, sub: str = "") -> str:
    sub_html = f'<div class="kpi-sub">{escape(sub)}</div>' if sub else ""
    return (
        f'<div class="kpi">'
        f'<div class="kpi-k">{escape(label)}</div>'
        f'<div class="kpi-v">{escape(value)}</div>'
        f"{sub_html}</div>"
    )


def render_html_report(ir: OpticsIR, *, title: str | None = None) -> str:
    """Render an ``OpticsIR`` into a standalone, print-ready offline HTML lab report."""
    report_title = title or f"Lumio Analysis Report — {ir.source.file_name}"
    main_svg = render_svg(ir, width=920, height=480)
    latex_code = render_latex(ir)

    kpis: list[str] = []
    if ir.modality == "beam_image_2d" and ir.beam_image is not None:
        bi = ir.beam_image
        kpis.append(_kpi_card("Frame Size", f"{bi.width} × {bi.height} px", ir.source.reader))
    else:
        sig = ir.active_signal
        kpis.append(
            _kpi_card(
                "Active Signal",
                f"{sig.point_count} pts",
                f"[{sig.x_min:.4g}, {sig.x_max:.4g}] {sig.x_axis.unit}",
            )
        )

    if ir.deconvolution is not None:
        d = ir.deconvolution
        kpis.append(
            _kpi_card(
                f"Deconvolution ({d.component_count} {d.model})",
                f"R² = {d.r_squared:.5f}",
                f"RMSE = {d.rmse:.4g}",
            )
        )
    elif ir.peaks:
        top = max(ir.peaks, key=lambda p: p.height)
        unit = ir.active_signal.x_axis.unit if ir.raw is not None else ""
        kpis.append(
            _kpi_card(
                f"Peaks Detected ({len(ir.peaks)})",
                f"{top.center:.2f} {unit}".strip(),
                f"Top peak · {top.model}",
            )
        )

    if ir.colorimetry is not None:
        c = ir.colorimetry
        cct = f"{c.cct_k:.0f} K" if c.cct_k is not None else "Off-locus"
        cri = (
            f"Ra {c.cri_ra:.1f} · R9 {c.cri_r9:.1f}"
            if c.cri_ra is not None and c.cri_r9 is not None
            else ""
        )
        kpis.append(_kpi_card("CIE 1931 / CCT", cct, f"({c.cie_x:.4f}, {c.cie_y:.4f})"))
        if cri:
            ler_s = f" · LER {c.ler_lm_per_w:.0f} lm/W" if c.ler_lm_per_w is not None else ""
            kpis.append(
                _kpi_card("CRI & Photometry", cri, f"Peak {c.peak_wavelength_nm:.1f} nm{ler_s}")
            )
        elif c.ler_lm_per_w is not None:
            kpis.append(
                _kpi_card(
                    "Luminous Efficacy",
                    f"{c.ler_lm_per_w:.1f} lm/W",
                    f"Peak {c.peak_wavelength_nm:.1f} nm",
                )
            )

    if ir.bandgap is not None:
        bg = ir.bandgap
        kpis.append(
            _kpi_card(
                "Tauc Bandgap Eg", f"{bg.eg_ev:.4f} eV", f"{bg.transition} · R² {bg.r_squared:.5f}"
            )
        )

    if ir.beam is not None:
        bm = ir.beam
        kpis.append(
            _kpi_card(
                "1/e² Beam Diameter",
                f"{bm.width_1e2_major:.1f} × {bm.width_1e2_minor:.1f} {bm.unit}",
                f"e={bm.ellipticity:.3f} · θ={bm.angle_deg:+.1f}° · R²={bm.r_squared:.4f}",
            )
        )

    if ir.thin_film is not None:
        tf = ir.thin_film
        disp = f"{tf.dispersion_model}" + (f" ({tf.material_preset})" if tf.material_preset else "")
        kpis.append(
            _kpi_card(
                "Thin-Film Thickness",
                f"{tf.thickness_nm:.2f} nm",
                f"{disp} · n={tf.refractive_index_film:.4f} · R²={tf.r_squared:.4f}",
            )
        )

    # Optional peak / deconvolution table
    peaks_section = ""
    if ir.peaks and ir.raw is not None:
        sig = ir.active_signal
        has_frac = any(p.area_fraction is not None for p in ir.peaks)
        frac_th = "<th>Area %</th>" if has_frac else ""
        rows_html: list[str] = []
        for idx, pk in enumerate(ir.peaks, start=1):
            fwhm_s = f"{pk.fwhm:.3f}" if pk.fwhm is not None else "—"
            area_s = f"{pk.area:.3f}" if pk.area is not None else "—"
            r2_s = f"{pk.r_squared:.5f}" if pk.r_squared is not None else "—"
            frac_td = (
                f"<td>{pk.area_fraction * 100.0:.2f}%</td>"
                if has_frac and pk.area_fraction is not None
                else ("<td>—</td>" if has_frac else "")
            )
            rows_html.append(
                f"<tr><td>{idx}</td><td>{pk.center:.3f}</td><td>{pk.height:.4f}</td>"
                f"<td>{fwhm_s}</td><td>{area_s}</td>{frac_td}"
                f"<td><code>{escape(pk.model)}</code></td><td>{r2_s}</td></tr>"
            )
        peaks_section = (
            '<section class="card">'
            f"<h2>Spectral Peaks ({len(ir.peaks)})</h2>"
            "<table><thead><tr>"
            f"<th>#</th><th>Center ({escape(sig.x_axis.unit)})</th>"
            f"<th>Height ({escape(sig.y_axis.unit)})</th>"
            f"<th>FWHM ({escape(sig.x_axis.unit)})</th><th>Area</th>{frac_th}"
            "<th>Model</th><th>R²</th>"
            f"</tr></thead><tbody>{''.join(rows_html)}</tbody></table></section>"
        )

    # Optional CIE horseshoe section
    cie_section = ""
    if ir.colorimetry is not None:
        c = ir.colorimetry
        cie_svg = render_cie_diagram_svg(ir, width=360, height=340)
        cie_rows = [
            ("CIE 1931 (x, y)", f"({c.cie_x:.4f}, {c.cie_y:.4f})"),
            ("CIE 1976 (u', v')", f"({c.cie_u_prime:.4f}, {c.cie_v_prime:.4f})"),
            (
                "CCT / Δuv",
                f"{c.cct_k:.1f} K / {c.duv:+.5f}"
                if c.cct_k is not None and c.duv is not None
                else "N/A",
            ),
            (
                "CRI Ra / R9",
                f"{c.cri_ra:.1f} / {c.cri_r9:.1f}"
                if c.cri_ra is not None and c.cri_r9 is not None
                else "N/A",
            ),
            ("LER (lm/W)", f"{c.ler_lm_per_w:.1f} lm/W" if c.ler_lm_per_w is not None else "N/A"),
            (
                "Excitation Purity",
                f"{c.excitation_purity * 100.0:.2f}%" if c.excitation_purity is not None else "N/A",
            ),
            (
                "Peak / Dominant λ",
                f"{c.peak_wavelength_nm:.2f} nm / "
                + (
                    f"{c.dominant_wavelength_nm:.2f} nm"
                    if c.dominant_wavelength_nm is not None
                    else "N/A"
                ),
            ),
        ]
        cie_tr = "".join(f"<tr><th>{escape(k)}</th><td>{escape(v)}</td></tr>" for k, v in cie_rows)
        cie_section = (
            '<section class="card">'
            "<h2>CIE 1931 Colorimetry &amp; Photometry</h2>"
            '<div class="two-col">'
            f'<div class="cie-box">{cie_svg}</div>'
            f'<table class="kv-table"><tbody>{cie_tr}</tbody></table>'
            "</div></section>"
        )

    # Warnings section
    warnings_section = ""
    if ir.warnings:
        items = "".join(
            f"<li><code>{escape(w.code)}</code> — {escape(w.message)}</li>" for w in ir.warnings
        )
        warnings_section = f'<section class="card warn-card"><h2>Diagnostic Warnings</h2><ul>{items}</ul></section>'

    # Provenance table
    prov_rows = "".join(
        "<tr>"
        f"<td>{i}</td><td><code>{escape(step.stage)}</code></td>"
        f"<td><code>{escape(step.algorithm)}</code></td>"
        f"<td><code>{escape(', '.join(f'{k}={v}' for k, v in step.params.items()) or '—')}</code></td>"
        "</tr>"
        for i, step in enumerate(ir.provenance, start=1)
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{escape(report_title)}</title>
  <style>
    :root {{
      --bg: #f8fafc; --card: #ffffff; --border: #e2e8f0;
      --text: #0f172a; --muted: #475569; --brand: #1d4ed8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 28px 20px 56px; background: var(--bg); color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.55;
    }}
    .wrap {{ max-width: 1020px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }}
    header {{
      background: var(--card); border: 1px solid var(--border); border-radius: 14px;
      padding: 20px 24px; display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 12px;
    }}
    header h1 {{ margin: 0; font-size: 1.25rem; letter-spacing: -0.02em; }}
    .meta-line {{ font-size: 0.82rem; color: var(--muted); margin-top: 4px; }}
    .badge {{
      font-size: 0.75rem; font-weight: 600; padding: 4px 10px; border-radius: 999px;
      background: #eff6ff; color: var(--brand); border: 1px solid #bfdbfe;
    }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }}
    .kpi {{
      background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;
    }}
    .kpi-k {{ font-size: 0.74rem; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi-v {{ font-size: 1.15rem; font-weight: 700; margin: 4px 0 2px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .kpi-sub {{ font-size: 0.78rem; color: var(--muted); }}
    .card {{
      background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 20px 22px;
    }}
    .card h2 {{ margin: 0 0 14px; font-size: 1rem; letter-spacing: -0.01em; }}
    .svg-box svg {{ width: 100%; height: auto; display: block; }}
    .two-col {{ display: grid; grid-template-columns: 360px 1fr; gap: 20px; align-items: center; }}
    @media (max-width: 760px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
    .cie-box svg {{ width: 100%; height: auto; display: block; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; }}
    th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }}
    th {{ background: #f8fafc; color: var(--muted); font-weight: 600; }}
    .kv-table th {{ width: 42%; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.82em;
      background: #f1f5f9; padding: 1px 5px; border-radius: 4px;
    }}
    .warn-card {{ border-color: #fde68a; background: #fffbeb; }}
    .warn-card ul {{ margin: 0; padding-left: 20px; font-size: 0.85rem; }}
    pre {{
      margin: 0; padding: 14px 16px; border-radius: 10px; background: #0f172a; color: #e2e8f0;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.78rem;
      overflow-x: auto; line-height: 1.5;
    }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }}
    .card-head h2 {{ margin: 0; }}
    .copy-btn {{
      border: 1px solid var(--border); background: var(--bg); color: var(--text);
      border-radius: 7px; padding: 5px 12px; font-size: 0.78rem; font-weight: 600; cursor: pointer;
    }}
    .copy-btn:hover {{ border-color: var(--brand); color: var(--brand); }}
    footer {{ text-align: center; font-size: 0.78rem; color: var(--muted); padding-top: 6px; }}
    @media print {{
      body {{ background: #ffffff; padding: 0; }}
      .copy-btn {{ display: none; }}
      .card, header, .kpi {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>{escape(report_title)}</h1>
        <div class="meta-line">
          Reader: <code>{escape(ir.source.reader)}</code> ·
          Modality: <code>{escape(ir.modality)}</code> ·
          SHA-256: <code>{escape(ir.source.sha256[:16])}...</code> ·
          Size: {ir.source.bytes:,} bytes
        </div>
      </div>
      <span class="badge">Lumio v{escape(ir.producer_version)} · OpticsIR v{escape(ir.schema_version)}</span>
    </header>

    <div class="kpi-grid">{"".join(kpis)}</div>

    <section class="card">
      <h2>Spectrum &amp; Analysis Visualization</h2>
      <div class="svg-box">{main_svg}</div>
    </section>

    {peaks_section}
    {cie_section}
    {warnings_section}

    <section class="card">
      <div class="card-head">
        <h2>LaTeX Booktabs Table</h2>
        <button type="button" class="copy-btn" onclick="navigator.clipboard&&navigator.clipboard.writeText(document.getElementById('lumio-tex').textContent);this.textContent='Copied!';setTimeout(()=>this.textContent='Copy LaTeX',1400)">Copy LaTeX</button>
      </div>
      <pre id="lumio-tex">{escape(latex_code)}</pre>
    </section>

    <section class="card">
      <h2>Deterministic Processing Provenance</h2>
      <table>
        <thead><tr><th>Step</th><th>Stage</th><th>Algorithm</th><th>Parameters</th></tr></thead>
        <tbody>{prov_rows}</tbody>
      </table>
    </section>

    <footer>Generated offline by Lumio v{escape(ir.producer_version)} · Local-first deterministic optics analysis</footer>
  </div>
</body>
</html>
"""


__all__ = ["render_html_report"]
