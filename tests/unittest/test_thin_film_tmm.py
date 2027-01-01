"""Analytical physics verification for Fresnel Transfer-Matrix Method (TMM) thin-film solver."""

from __future__ import annotations

import math

import numpy as np
import pytest

from lumio.processing import compute_tmm_spectrum, fit_thin_film_thickness
from lumio.schema import AxisSpec, OpticsIR, SignalSeries, SourceInfo


def test_tmm_fresnel_bare_substrate_and_energy_conservation() -> None:
    wl = np.linspace(400.0, 800.0, 81)
    n_sub = 1.52

    # Bare air/glass interface: exact Fresnel normal-incidence R = ((n_s - 1)/(n_s + 1))^2
    R_bare, T_bare = compute_tmm_spectrum(wl, [], n_ambient=1.0, n_substrate=n_sub, angle_deg=0.0)
    expected_r = ((n_sub - 1.0) / (n_sub + 1.0)) ** 2
    assert np.allclose(R_bare, expected_r, atol=1e-12)
    assert np.allclose(R_bare + T_bare, 1.0, atol=1e-12)

    # Lossless multi-layer stack at oblique angle must conserve R + T == 1 for s, p, unpolarized
    for pol in ("s", "p", "unpolarized"):
        R, T = compute_tmm_spectrum(
            wl,
            [(1.38, 100.0), (2.15, 220.0)],
            n_ambient=1.0,
            n_substrate=n_sub,
            angle_deg=35.0,
            polarization=pol,  # type: ignore[arg-type]
        )
        assert np.allclose(R + T, 1.0, atol=1e-12)


def test_tmm_quarter_wave_ar_coating_zero_reflectance() -> None:
    # Ideal quarter-wave AR coating: n_film = sqrt(n_0 * n_s), d = lambda_0 / (4 * n_film)
    n_sub = 1.52
    n_ar = math.sqrt(1.0 * n_sub)
    lam0 = 550.0
    d_ar = lam0 / (4.0 * n_ar)

    R, T = compute_tmm_spectrum(np.array([lam0]), [(n_ar, d_ar)], n_ambient=1.0, n_substrate=n_sub)
    assert R[0] < 1e-12
    assert T[0] == pytest.approx(1.0, abs=1e-12)


def test_tmm_single_layer_thickness_fitting_recovery() -> None:
    wl = np.linspace(400.0, 900.0, 251)
    n_film = 1.95
    n_sub = 1.52
    d_true = 485.0

    R_true, _ = compute_tmm_spectrum(wl, [(n_film, d_true)], n_ambient=1.0, n_substrate=n_sub)
    rng = np.random.default_rng(123)
    R_noisy_pct = np.clip((R_true + rng.normal(0.0, 0.002, size=wl.size)) * 100.0, 0.0, 100.0)

    ir = OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(file_name="film.csv", reader="delimited", sha256="f" * 64, bytes=1024),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm"),
            y_axis=AxisSpec(label="Reflectance", unit="reflectance_pct"),
            x=tuple(float(v) for v in wl),
            y=tuple(float(v) for v in R_noisy_pct),
        ),
    )

    fitted = fit_thin_film_thickness(
        ir,
        n_film=n_film,
        n_substrate=n_sub,
        thickness_bounds_nm=(100.0, 1000.0),
    )
    assert fitted.thin_film is not None
    assert abs(fitted.thin_film.thickness_nm - d_true) / d_true < 0.01
    assert fitted.thin_film.r_squared > 0.995
