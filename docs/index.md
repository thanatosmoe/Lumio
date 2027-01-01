<div align="center" markdown>

![Lumio](assets/logo.png){ width="300" }

**Local-first, open-source parsing and deterministic physics analysis for optoelectronic & spectroscopic measurement data.**

[Get Started](getting-started/quickstart.md){ .md-button .md-button--primary }
[Launch WebUI](getting-started/webui.md){ .md-button }
[GitHub Repo](https://github.com/thanatosmoe/Lumio){ .md-button }

</div>

---

**Lumio** converts fragmented raw instrument files (UV-Vis-NIR, PL/LED emission, Raman, FTIR, thin-film reflectance/transmittance, and 2D laser beam profiles) into a single validated, immutable intermediate representation (**`OpticsIR` v1.0**), runs auditable deterministic physics pipelines, and exports publication-ready artifacts.

![Lumio Local Offline WebUI](assets/webui_demo.png)

## Why Lumio?

<div class="grid cards" markdown>

- **Local-First & Privacy-Safe**

    ---

    Runs 100% offline on your machine. Zero telemetry, zero accounts, zero silent uploads of laboratory or factory measurement data.

- **Deterministic Physics**

    ---

    Exact CODATA 2018/2022 constants, sparse $O(N)$ baseline solvers, CIE 1931 + CIE 13.3 CRI ($R_a$/$R_9$), Tauc bandgap, 2D Gaussian beam fitting, and exact Fresnel TMM.

- **Immutable `OpticsIR` v1.0**

    ---

    Pydantic v2 schema with frozen `raw` arrays, conservative unit handling (never silently guessing missing units), structured warnings, and a complete `ProvenanceStep` audit log.

- **Multi-Surface & Lean Core**

    ---

    Use via Python SDK, Typer CLI (`lumio`), offline local WebUI (`lumio webui`), or stdio MCP server (`lumio mcp`). Core depends only on `numpy`, `scipy`, `pydantic`, and `typer`.

</div>

## Dataflow Architecture

```mermaid
flowchart LR
    A["Raw Instrument Files<br/>.spc / .jdx / .txt / .wdf / .spa / .csv / .png"] --> B["lumio.readers<br/>Sniff &amp; Static Registry"]
    B --> C["lumio.schema<br/>Immutable OpticsIR v1.0"]
    C --> D["lumio.processing<br/>Units · Baseline · Smooth · Norm<br/>Peaks · CIE/CRI · Tauc · Beam · TMM"]
    D --> E["lumio.render<br/>JSON · Markdown · LaTeX · SVG"]
    E --> F["lumio.api<br/>SDK · CLI · WebUI · MCP"]
```
