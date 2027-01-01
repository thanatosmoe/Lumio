"""Analytical ground-truth tests for 2D laser beam image reading and Gaussian fitting."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from lumio import parse
from lumio.errors import MalformedFileError
from lumio.processing import fit_beam_gaussian_2d
from lumio.readers import BeamImageReader, resolve_reader
from lumio.render import render_latex, render_markdown, render_svg
from lumio.schema import BeamImageData, OpticsIR, SourceInfo


def _synth_beam_matrix(
    *,
    width: int = 80,
    height: int = 72,
    x0: float = 38.5,
    y0: float = 34.2,
    sx: float = 11.0,
    sy: float = 6.5,
    angle_deg: float = 28.0,
    amp: float = 210.0,
    bg: float = 12.0,
) -> np.ndarray:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    th = math.radians(angle_deg)
    dx = xx - x0
    dy = yy - y0
    xp = dx * math.cos(th) + dy * math.sin(th)
    yp = -dx * math.sin(th) + dy * math.cos(th)
    return bg + amp * np.exp(-0.5 * ((xp / sx) ** 2 + (yp / sy) ** 2))


def test_2d_rotated_gaussian_beam_width_recovery_under_1pct() -> None:
    sx_true, sy_true = 12.0, 7.2
    angle_true = 30.0
    mat = _synth_beam_matrix(
        x0=41.3,
        y0=33.7,
        sx=sx_true,
        sy=sy_true,
        angle_deg=angle_true,
        amp=200.0,
        bg=15.0,
    )
    ir = OpticsIR(
        modality="beam_image_2d",
        source=SourceInfo(file_name="beam.png", reader="beam_image", sha256="e" * 64, bytes=2048),
        beam_image=BeamImageData(
            width=mat.shape[1],
            height=mat.shape[0],
            pixel_size_um=5.5,
            pixels=tuple(tuple(float(v) for v in row) for row in mat),
        ),
    )

    fitted = fit_beam_gaussian_2d(ir)
    assert fitted.beam is not None
    bm = fitted.beam
    assert bm.unit == "um"
    expected_w_maj = 4.0 * sx_true * 5.5
    expected_w_min = 4.0 * sy_true * 5.5
    assert abs(bm.width_1e2_major - expected_w_maj) / expected_w_maj < 0.01
    assert abs(bm.width_1e2_minor - expected_w_min) / expected_w_min < 0.01
    assert abs(bm.ellipticity - (sy_true / sx_true)) < 0.01
    assert abs(bm.angle_deg - angle_true) < 0.5
    assert bm.r_squared > 0.9999

    # Renderers handle 2D beam modality cleanly
    md = render_markdown(fitted)
    assert "2D Gaussian Laser Beam Profile" in md
    tex = render_latex(fitted)
    assert r"\toprule" in tex
    svg = render_svg(fitted)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "ellipse" in svg


def test_beam_image_reader_png_and_malformed(tmp_path: Path) -> None:
    PIL_Image = pytest.importorskip("PIL.Image")

    mat = np.clip(
        _synth_beam_matrix(width=64, height=64, x0=31.0, y0=30.0, sx=9.0, sy=6.0, angle_deg=0.0),
        0,
        255,
    ).astype(np.uint8)
    png_path = tmp_path / "laser_spot.png"
    PIL_Image.fromarray(mat, mode="L").save(png_path)

    reader, conf = resolve_reader(png_path)
    assert reader.id == "beam_image"
    assert conf >= 0.9

    result = parse(png_path, fit_beam=True, pixel_size_um=4.8)
    assert result.ir.modality == "beam_image_2d"
    assert result.beam is not None
    assert abs(result.beam.width_1e2_major - 4.0 * 9.0 * 4.8) / (4.0 * 9.0 * 4.8) < 0.02
    assert result.beam.r_squared > 0.998

    # Corrupt PNG raises MalformedFileError
    bad_png = tmp_path / "corrupt.png"
    bad_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
    with pytest.raises(MalformedFileError):
        BeamImageReader().read(bad_png)
