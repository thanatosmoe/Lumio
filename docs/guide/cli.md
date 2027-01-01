# CLI Reference

All CLI commands delegate to `lumio.api` and use consistent exit codes: `0` success, `1` domain/user error (`LumioError`), `2` CLI usage error.

You can invoke Lumio as `lumio ...` or `python -m lumio ...`.

## `lumio readers`

List all registered instrument readers, extensions, and sniffing priority:

```bash
lumio readers [--json]
```

## `lumio inspect`

Fast format sniffing, metadata readout, and bounded axis ranges without heavy processing:

```bash
lumio inspect <FILE> [--format auto] [--x-unit UNIT] [--y-unit UNIT] [--excitation-nm NM] [--pixel-size-um UM] [--json]
```

## `lumio parse`

Parse, process, and render an optical spectrum or 2D laser beam profile:

```bash
lumio parse <FILE> [OPTIONS]
```

Key options:

| Option | Values / Default | Description |
| :--- | :--- | :--- |
| `-o, --output PATH` | stdout if omitted | Destination path (`.md`, `.json`, `.tex`, `.svg`, `.csv`, `.tsv`, `.png`, `.pdf`) |
| `--format, -f ID` | `auto` | Force specific reader ID |
| `--x-unit`, `--y-unit` | from file | Override missing source physical units |
| `--target-x-unit`, `--target-y-unit` | none | Convert X/Y axes using exact CODATA/optical formulas |
| `--baseline` | `none` \| `als` \| `airpls` \| `poly` | Baseline subtraction algorithm |
| `--smooth` | `none` \| `savgol` \| `gaussian` | Smoothing filter |
| `--normalize` | `none` \| `max` \| `minmax` \| `area` \| `zscore` | Intensity normalization |
| `--peaks` / `--peak-model` | `gaussian` \| `lorentzian` \| `voigt` \| `none` | Peak detection & line-shape fitting |
| `--cie` | flag | Compute CIE 1931, Planckian CCT/Duv, and CIE 13.3 CRI ($R_a$/$R_9$) |
| `--bandgap` | `direct_allowed` \| `indirect_allowed` | Estimate Tauc plot optical bandgap |
| `--beam` / `--pixel-size-um` | flag / float | Fit 2D rotated elliptical Gaussian to beam profile image |
| `--thin-film-n` / `--thin-film-n-sub` | float / `1.52` | Fit single-layer thin-film thickness via TMM |
| `--summary-only` | flag | Omit raw float arrays when outputting JSON |

## `lumio convert`

Convert between formats and exact physical units:

```bash
lumio convert <INPUT> -o <OUTPUT> [--x-unit eV] [--y-unit absorbance] [--source-x-unit nm] [--excitation-nm 532]
```

## `lumio compare`

Analyze and compare two or more spectra side-by-side:

```bash
lumio compare <FILE1> <FILE2> [...] [--normalize max] [--baseline als] [--peaks] [--cie] [-o overlay.svg]
```

## `lumio webui` & `lumio mcp`

```bash
lumio webui [--host 127.0.0.1] [--port 7860]
lumio mcp
```
