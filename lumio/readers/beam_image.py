"""Reader for 2D laser beam profile images (.png, .tiff, .tif, .bmp) with lazy imaging imports."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np

from ..errors import DependencyMissingError, MalformedFileError
from ..schema import (
    BeamImageData,
    DiagnosticWarning,
    InstrumentMetadata,
    OpticsIR,
    ProvenanceStep,
)
from .base import ReadOptions, compute_source_info, read_file_bytes

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_TIFF_LE_MAGIC = b"II*\x00"
_TIFF_BE_MAGIC = b"MM\x00*"
_BMP_MAGIC = b"BM"


class BeamImageReader:
    """Reader for 2D laser beam intensity profile images (lazy-loads Pillow / tifffile)."""

    id: str = "beam_image"
    display_name: str = "2D Laser Beam Profile Image (.png, .tiff, .bmp)"
    extensions: tuple[str, ...] = (".png", ".tiff", ".tif", ".bmp")
    priority: int = 55

    def sniff(self, path: Path, head: bytes) -> float:
        if len(head) < 8:
            return 0.0
        is_magic = (
            head.startswith(_PNG_MAGIC)
            or head.startswith(_TIFF_LE_MAGIC)
            or head.startswith(_TIFF_BE_MAGIC)
            or head.startswith(_BMP_MAGIC)
        )
        if not is_magic:
            return 0.0
        return 0.92 if path.suffix.lower() in self.extensions else 0.70

    def read(self, path: Path, *, options: ReadOptions | None = None) -> OpticsIR:
        raw_bytes = read_file_bytes(path)
        arr, mode_label, bit_depth = self._decode_image(path, raw_bytes)

        if arr.ndim != 2 or arr.shape[0] < 2 or arr.shape[1] < 2:
            raise MalformedFileError(
                f"Beam profile image {path.name} has invalid shape {arr.shape}; expected 2D >= 2x2.",
            )
        if not np.all(np.isfinite(arr)):
            raise MalformedFileError(f"Beam profile image {path.name} contains non-finite values.")

        height, width = int(arr.shape[0]), int(arr.shape[1])
        pixel_size_um = options.pixel_size_um if options else None
        warnings: list[DiagnosticWarning] = []
        if pixel_size_um is None:
            warnings.append(
                DiagnosticWarning(
                    code="uncalibrated_pixel_pitch",
                    message=(
                        "Detector pixel_size_um was not specified; 2D beam metrics will be "
                        "reported in pixels (px). Pass --pixel-size-um to calibrate in micrometers."
                    ),
                )
            )
        if mode_label.upper() in ("RGB", "RGBA"):
            warnings.append(
                DiagnosticWarning(
                    code="rgb_converted_to_luminance",
                    message=(
                        f"Multi-channel {mode_label} image was converted to Rec.709 luminance "
                        "for 2D beam intensity analysis."
                    ),
                )
            )

        pixels = tuple(tuple(float(v) for v in row) for row in arr)
        beam_data = BeamImageData(
            width=width,
            height=height,
            pixel_size_um=pixel_size_um,
            intensity_unit="counts",
            pixels=pixels,
        )
        instrument = InstrumentMetadata(
            extra={"image_mode": mode_label, "bit_depth": bit_depth},
        )
        return OpticsIR(
            modality="beam_image_2d",
            source=compute_source_info(path, self.id, raw_bytes),
            instrument=instrument,
            beam_image=beam_data,
            warnings=warnings,
            provenance=[
                ProvenanceStep(
                    stage="read",
                    algorithm=self.id,
                    params={
                        "width": width,
                        "height": height,
                        "mode": mode_label,
                        "pixel_size_um": pixel_size_um,
                    },
                )
            ],
        )

    @staticmethod
    def _decode_image(path: Path, raw_bytes: bytes) -> tuple[np.ndarray, str, int]:
        # Prefer tifffile for scientific 16/32-bit TIFFs if installed; otherwise Pillow
        if path.suffix.lower() in (".tif", ".tiff"):
            try:
                import tifffile

                arr = np.asarray(tifffile.imread(io.BytesIO(raw_bytes)))
                bit_depth = int(arr.dtype.itemsize * 8)
                if arr.ndim == 3 and arr.shape[-1] in (3, 4):
                    rgb = arr[..., :3].astype(np.float64)
                    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
                    return lum, "RGB", bit_depth
                if arr.ndim == 2:
                    return arr.astype(np.float64), "GRAY", bit_depth
            except ImportError:
                pass
            except Exception as exc:
                raise MalformedFileError(
                    f"Corrupt or unreadable TIFF beam image {path.name}: {exc}"
                ) from exc

        try:
            from PIL import Image
        except ImportError as exc:
            raise DependencyMissingError(
                "Pillow (or tifffile) is required to read 2D laser beam profile images.",
                hint='Install the imaging extra: pip install "lumio-optics[imaging]"',
            ) from exc

        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                orig_mode = img.mode
                if orig_mode in ("RGB", "RGBA"):
                    rgb = np.asarray(img.convert("RGB"), dtype=np.float64)
                    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
                    return lum, orig_mode, 8
                if orig_mode in ("I;16", "I;16L", "I;16B", "I", "F"):
                    arr = np.asarray(img, dtype=np.float64)
                    bits = 16 if "16" in orig_mode else 32
                    return arr, orig_mode, bits
                arr = np.asarray(img.convert("L"), dtype=np.float64)
                return arr, orig_mode, 8
        except Exception as exc:
            raise MalformedFileError(
                f"Corrupt or unsupported beam image {path.name}: {exc}"
            ) from exc


__all__ = ["BeamImageReader"]
