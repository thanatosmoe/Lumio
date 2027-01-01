"""Analytical ground-truth physics regression tests for Lumio processing algorithms."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.special import voigt_profile

from lumio.errors import AnalysisNotApplicableError
from lumio.processing import (
    apply_baseline_airpls,
    apply_baseline_als,
    apply_baseline_polynomial,
    apply_smooth_gaussian,
    apply_smooth_savgol,
    compute_colorimetry,
    compute_tauc_bandgap,
    detect_and_fit_peaks,
)
from lumio.schema import AxisSpec, OpticsIR, SignalSeries, SourceInfo

# Official CIE Standard Illuminant D65 relative spectral power distribution (380-780 nm, 5 nm)
_CIE_D65_5NM: tuple[tuple[float, float], ...] = (
    (380, 49.9755),
    (385, 52.3118),
    (390, 54.6482),
    (395, 68.7015),
    (400, 82.7549),
    (405, 87.1204),
    (410, 91.4860),
    (415, 92.4589),
    (420, 93.4318),
    (425, 90.0570),
    (430, 86.6823),
    (435, 95.7736),
    (440, 104.865),
    (445, 110.936),
    (450, 117.008),
    (455, 117.410),
    (460, 117.812),
    (465, 116.336),
    (470, 114.861),
    (475, 115.392),
    (480, 115.923),
    (485, 112.367),
    (490, 108.811),
    (495, 109.082),
    (500, 109.354),
    (505, 108.578),
    (510, 107.802),
    (515, 106.296),
    (520, 104.790),
    (525, 106.239),
    (530, 107.689),
    (535, 106.047),
    (540, 104.405),
    (545, 104.225),
    (550, 104.046),
    (555, 102.023),
    (560, 100.000),
    (565, 98.1671),
    (570, 96.3342),
    (575, 96.0611),
    (580, 95.7880),
    (585, 92.2368),
    (590, 88.6856),
    (595, 89.3459),
    (600, 90.0062),
    (605, 89.8026),
    (610, 89.5991),
    (615, 88.6489),
    (620, 87.6987),
    (625, 85.4936),
    (630, 83.2886),
    (635, 83.4939),
    (640, 83.6992),
    (645, 81.8630),
    (650, 80.0268),
    (655, 80.1207),
    (660, 80.2146),
    (665, 81.2462),
    (670, 82.2778),
    (675, 80.2810),
    (680, 78.2842),
    (685, 74.0027),
    (690, 69.7213),
    (695, 70.6652),
    (700, 71.6091),
    (705, 72.9790),
    (710, 74.3490),
    (715, 67.9765),
    (720, 61.6040),
    (725, 65.7448),
    (730, 69.8856),
    (735, 72.4863),
    (740, 75.0870),
    (745, 69.3398),
    (750, 63.5927),
    (755, 55.0054),
    (760, 46.4182),
    (765, 56.6118),
    (770, 66.8054),
    (775, 65.0941),
    (780, 63.3828),
)


def _make_ir(
    x: np.ndarray,
    y: np.ndarray,
    *,
    x_unit: str = "nm",
    x_label: str = "Wavelength",
    y_unit: str = "intensity_au",
    y_label: str = "Intensity",
) -> OpticsIR:
    return OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(file_name="analytic.csv", reader="delimited", sha256="d" * 64, bytes=512),
        raw=SignalSeries(
            x_axis=AxisSpec(label=x_label, unit=x_unit),
            y_axis=AxisSpec(label=y_label, unit=y_unit),
            x=tuple(float(v) for v in x),
            y=tuple(float(v) for v in y),
        ),
    )


def test_gaussian_and_lorentzian_and_voigt_peak_recovery() -> None:
    x = np.linspace(400.0, 700.0, 1201)

    # 1. Gaussian peak ground truth
    x0_true, amp_true, sigma_true = 532.4, 250.0, 6.5
    fwhm_true = 2.0 * math.sqrt(2.0 * math.log(2.0)) * sigma_true
    area_true = amp_true * sigma_true * math.sqrt(2.0 * math.pi)
    y_gauss = amp_true * np.exp(-0.5 * ((x - x0_true) / sigma_true) ** 2)

    ir_g = detect_and_fit_peaks(_make_ir(x, y_gauss), model="gaussian")
    assert len(ir_g.peaks) == 1
    pk_g = ir_g.peaks[0]
    assert pk_g.model == "gaussian"
    assert abs(pk_g.center - x0_true) < 0.01
    assert pk_g.fwhm is not None
    assert abs(pk_g.fwhm - fwhm_true) / fwhm_true < 0.005
    assert pk_g.area is not None
    assert abs(pk_g.area - area_true) / area_true < 0.005
    assert pk_g.r_squared is not None and pk_g.r_squared > 0.9999

    # 2. Lorentzian peak ground truth (with realistic low noise)
    rng = np.random.default_rng(42)
    x0_l, amp_l, gamma_l = 610.2, 180.0, 5.0
    fwhm_l = 2.0 * gamma_l
    y_lor = amp_l * (gamma_l**2) / ((x - x0_l) ** 2 + gamma_l**2) + rng.normal(
        0.0, 0.3, size=x.size
    )

    ir_l = detect_and_fit_peaks(_make_ir(x, y_lor), model="lorentzian")
    assert len(ir_l.peaks) == 1
    pk_l = ir_l.peaks[0]
    assert pk_l.model == "lorentzian"
    assert abs(pk_l.center - x0_l) < 0.05
    assert pk_l.fwhm is not None
    assert abs(pk_l.fwhm - fwhm_l) / fwhm_l < 0.01

    # 3. Voigt peak ground truth
    x0_v, area_v, sig_v, gam_v = 485.0, 2000.0, 3.0, 2.5
    y_voigt = area_v * voigt_profile(x - x0_v, sig_v, gam_v)
    ir_v = detect_and_fit_peaks(_make_ir(x, y_voigt), model="voigt")
    assert len(ir_v.peaks) == 1
    pk_v = ir_v.peaks[0]
    assert pk_v.model == "voigt"
    assert abs(pk_v.center - x0_v) < 0.02
    assert pk_v.area is not None
    assert abs(pk_v.area - area_v) / area_v < 0.02


def test_als_airpls_and_poly_baseline_recovery() -> None:
    x = np.linspace(400.0, 1800.0, 701)
    t = (x - 400.0) / 1400.0
    true_baseline = 50.0 + 180.0 * np.exp(-2.2 * t) + 35.0 * (t**2)
    peaks = 400.0 * np.exp(-0.5 * ((x - 750.0) / 12.0) ** 2) + 600.0 * np.exp(
        -0.5 * ((x - 1250.0) / 15.0) ** 2
    )
    y_total = true_baseline + peaks
    ir = _make_ir(x, y_total, x_unit="cm-1", x_label="Raman Shift")

    raw_rmse = float(np.sqrt(np.mean(true_baseline**2)))

    # ALS must reduce baseline RMSE by > 95%
    ir_als = apply_baseline_als(ir, lam=1e6, p=0.002, max_iter=30)
    assert ir_als.baseline is not None
    als_rmse = float(np.sqrt(np.mean((np.asarray(ir_als.baseline) - true_baseline) ** 2)))
    assert (1.0 - als_rmse / raw_rmse) > 0.95

    # AirPLS also recovers smooth baseline accurately
    ir_air = apply_baseline_airpls(ir, lam=1e6, max_iter=25)
    assert ir_air.baseline is not None
    air_rmse = float(np.sqrt(np.mean((np.asarray(ir_air.baseline) - true_baseline) ** 2)))
    assert (1.0 - air_rmse / raw_rmse) > 0.90

    # ModPoly on exact cubic polynomial baseline
    poly_true = 20.0 + 120.0 * t - 40.0 * (t**2) + 30.0 * (t**3)
    ir_poly = apply_baseline_polynomial(_make_ir(x, poly_true + peaks, x_unit="cm-1"), degree=3)
    assert ir_poly.baseline is not None
    poly_rmse = float(np.sqrt(np.mean((np.asarray(ir_poly.baseline) - poly_true) ** 2)))
    assert poly_rmse < 2.0


def test_smoothing_reduces_high_frequency_noise() -> None:
    rng = np.random.default_rng(7)
    x = np.linspace(400.0, 700.0, 301)
    clean = 100.0 * np.exp(-0.5 * ((x - 550.0) / 25.0) ** 2)
    noisy = clean + rng.normal(0.0, 4.0, size=x.size)
    ir = _make_ir(x, noisy)

    raw_err = float(np.sqrt(np.mean((noisy - clean) ** 2)))
    sg = apply_smooth_savgol(ir, window_length=15, polyorder=3)
    g = apply_smooth_gaussian(ir, sigma=2.0)

    assert sg.processed is not None and g.processed is not None
    sg_err = float(np.sqrt(np.mean((np.asarray(sg.processed.y) - clean) ** 2)))
    g_err = float(np.sqrt(np.mean((np.asarray(g.processed.y) - clean) ** 2)))
    assert sg_err < 0.55 * raw_err
    assert g_err < 0.55 * raw_err


def test_cie1931_colorimetry_d65_accuracy_gate() -> None:
    arr = np.asarray(_CIE_D65_5NM, dtype=np.float64)
    ir = _make_ir(arr[:, 0], arr[:, 1], x_unit="nm", y_unit="irradiance")
    res = compute_colorimetry(ir)

    assert res.colorimetry is not None
    c = res.colorimetry
    # Architecture accuracy gate: D65 -> x = 0.3127 ± 0.001, y = 0.3290 ± 0.001, CCT = 6504 ± 30 K
    assert abs(c.cie_x - 0.3127) < 0.001
    assert abs(c.cie_y - 0.3290) < 0.001
    assert c.cct_k is not None
    assert abs(c.cct_k - 6504.0) < 30.0
    assert c.duv is not None and abs(c.duv) < 0.006


def test_cie1931_warnings_for_partial_band_and_monochromatic_led() -> None:
    # Narrow green laser/LED at 525 nm spanning only 480-600 nm -> partial coverage + off Planckian locus
    x = np.linspace(480.0, 600.0, 121)
    y = 100.0 * np.exp(-0.5 * ((x - 525.0) / 4.0) ** 2)
    res = compute_colorimetry(_make_ir(x, y, x_unit="nm", y_unit="counts"))
    assert res.colorimetry is not None
    assert res.colorimetry.cct_k is None
    codes = {w.code for w in res.warnings}
    assert "partial_visible_coverage" in codes
    assert "off_planckian_locus" in codes


def test_tauc_bandgap_direct_and_indirect_recovery() -> None:
    # 1. Direct allowed bandgap Eg = 2.40 eV in wavelength (nm) absorbance spectrum
    eg_direct = 2.40
    wl = np.linspace(340.0, 750.0, 411)
    energy = 1239.8419843320026 / wl
    # Ideal direct allowed: (alpha * E)^2 = C * max(E - Eg, 0) -> alpha = sqrt(C * max(E - Eg, 0)) / E
    c_scale = 4.0
    absorbance = np.where(
        energy > eg_direct,
        np.sqrt(c_scale * np.maximum(energy - eg_direct, 0.0)) / energy,
        0.005 * np.exp((energy - eg_direct) * 15.0),
    )
    ir_abs = _make_ir(wl, absorbance, x_unit="nm", y_unit="absorbance", y_label="Absorbance")
    res_dir = compute_tauc_bandgap(ir_abs, transition="direct_allowed")
    assert res_dir.bandgap is not None
    assert abs(res_dir.bandgap.eg_ev - eg_direct) < 0.05
    assert res_dir.bandgap.r_squared > 0.99

    # 2. Same spectrum expressed as % Transmittance
    t_pct = 100.0 * np.power(10.0, -absorbance)
    ir_t = _make_ir(wl, t_pct, x_unit="nm", y_unit="transmittance_pct", y_label="Transmittance")
    res_t = compute_tauc_bandgap(ir_t, transition="direct_allowed")
    assert res_t.bandgap is not None
    assert abs(res_t.bandgap.eg_ev - eg_direct) < 0.05

    # 3. Indirect allowed bandgap Eg = 1.50 eV: (alpha * E)^0.5 = C * max(E - Eg, 0)
    eg_indirect = 1.50
    e_grid = np.linspace(1.0, 2.5, 301)
    abs_ind = np.where(
        e_grid > eg_indirect,
        (1.8 * np.maximum(e_grid - eg_indirect, 0.0)) ** 2 / e_grid,
        0.0,
    )
    ir_ind = _make_ir(e_grid, abs_ind, x_unit="eV", y_unit="absorbance", y_label="Absorbance")
    res_ind = compute_tauc_bandgap(ir_ind, transition="indirect_allowed")
    assert res_ind.bandgap is not None
    assert abs(res_ind.bandgap.eg_ev - eg_indirect) < 0.05

    # 4. Incompatible Y-unit (counts) raises AnalysisNotApplicableError
    ir_counts = _make_ir(wl, absorbance, x_unit="nm", y_unit="counts")
    with pytest.raises(AnalysisNotApplicableError):
        compute_tauc_bandgap(ir_counts, transition="direct_allowed")
