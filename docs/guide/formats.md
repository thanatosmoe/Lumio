# Supported Instrument Formats

Lumio uses conservative header/magic-byte sniffing with an explicit static priority registry (`lumio/readers/registry.py`). Generic tabular fallbacks carry the lowest priority (`10`) so vendor-specific formats are never hijacked.

## Built-in Readers

| Reader ID | Vendor / Standard Format | Extensions | Priority | Key Capabilities |
| :--- | :--- | :--- | :---: | :--- |
| `bruker_opus` | Bruker OPUS Binary | `.0`, `.1`, `.2`, `.opus` | 85 | Magic `\x0a\x0a\xfe\xfe` block directory parser (`AB`/`TR`/`RF`/`SC` data + `FXV`/`LXV`/`NPT`/`CSF` params + instrument metadata) |
| `renishaw_wdf` | Renishaw WiRE Binary WDF | `.wdf` | 85 | `WDF1` block parser (`DATA`, `XLST`, `YLST`), laser excitation wavenumber -> nm conversion, multi-spectrum warning |
| `thermo_spa` | Thermo Fisher OMNIC Binary SPA | `.spa` | 85 | Section directory parser (`Spectral Data File`), scan count, absorbance / transmittance / reflectance unit mapping |
| `spc` | Galactic / Thermo / Grams Binary SPC | `.spc` | 80 | New format `0x4B` (512-byte header, float32 / int32 / int16 `TSPREC`, `TXVALS` / `TXYXYS`, custom `TALABS`) and legacy `0x4D` (224-byte header) |
| `jcamp` | JCAMP-DX Standard | `.dx`, `.jdx`, `.jcamp` | 70 | `XYDATA` & `XYPOINTS`, `XFACTOR`/`YFACTOR`, descending FTIR axes, and ASDF compressed decoding (`AFFN`, `SQZ`, `DIF`, `DUP` with checkpoint deduplication) |
| `agilent_cary` | Agilent / Varian Cary WinUV CSV | `.csv` | 65 | Dual-header sample + axis parser (`Wavelength (nm),Abs/%T/%R`), footer instrument metadata extraction, multi-channel warning |
| `ocean_optics` | Ocean Insight / OceanView / SpectraSuite | `.txt`, `.sco`, `.scope` | 60 | Integration time, averages, boxcar width, spectrometer serial, European decimal commas (`450,25\t1234,50`) |
| `beam_image` | 2D Laser Beam Profile Images | `.png`, `.tiff`, `.tif`, `.bmp` | 55 | Lazy Pillow / `tifffile` decoding (8/16/32-bit grayscale & RGB luminance), optional `pixel_size_um` calibration |
| `delimited` | Thorlabs / Avantes / Generic CSV & TSV | `.csv`, `.tsv`, `.txt`, `.dat`, `.asc` | 10 | Comment metadata extraction, header unit parsing, conservative fallback |

## Explicit Format & Unit Overrides

When an input file omits physical units (common in bare two-column `.csv` files), Lumio marks `unit="unknown"` and attaches a `DiagnosticWarning(code="missing_x_unit")` instead of silently guessing nanometers.

Override reader selection or units explicitly:

```bash
# Force a specific reader and declare missing units
lumio parse bare_table.csv --format delimited --x-unit nm --y-unit absorbance --bandgap direct_allowed
```

Want to add a new vendor format? Follow the 3-file checklist in [Adding a Reader Plugin](../reader-guide.md).
