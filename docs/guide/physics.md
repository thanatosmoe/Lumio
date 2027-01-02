# Deterministic Physics & Algorithms

Every processing stage in Lumio is a pure, deterministic function operating on `OpticsIR`: it never mutates `ir.raw` and always appends a `ProvenanceStep` capturing exact algorithm parameters.

## 1. Exact CODATA Spectral Unit Conversions

Lumio uses exact SI / CODATA 2018–2022 defining constants:

$$
h = 6.62607015 \times 10^{-34}\ \text{J}\cdot\text{s}, \quad c = 299\,792\,458\ \text{m/s}, \quad e = 1.602176634 \times 10^{-19}\ \text{C}
$$

$$
\frac{hc}{e} = 1239.8419843320026\ \text{eV}\cdot\text{nm}
$$

- Supported X units: `nm`, `um`, `cm-1`, `eV`, `THz`.
- Reciprocal transforms automatically re-sort the X-axis monotonically ascending while keeping `y` and `baseline` aligned.
- **Raman shift safety**: Converting a Raman shift axis (`cm-1`) to `nm` / `eV` / `THz` requires an explicit `--excitation-nm` laser wavelength; otherwise `UnitConversionError` is raised.
- Supported optical Y transforms: `transmittance_pct` ↔ `transmittance_frac` ↔ `absorbance` ($A = -\log_{10} T$), and `reflectance_pct` ↔ `reflectance_frac`.

## 2. Baseline Subtraction & Smoothing

- **ALS (Asymmetric Least Squares, Eilers & Boelens 2005)** and **AirPLS (Zhang et al. 2010)**: solved via sparse banded linear systems (`scipy.sparse.linalg.spsolve`) in $O(N)$ memory and time.
- **Iteratively Reweighted Polynomial**: non-destructive asymmetric IRLS polynomial fit that prevents edge clipping under tall interior peaks.
- **Smoothing**: Savitzky-Golay (`savgol`) and 1D Gaussian convolution (`gaussian`).
- **Normalization**: `max`, `minmax`, `area` ($\int |y(x)|\,dx = 1$), and `zscore`.

## 3. Peak Detection, Line-Shape Fitting & Global Multi-Peak Deconvolution

- Peak detection via `scipy.signal.find_peaks` + half-maximum width initialization, with valley-clipped local windows for isolated peaks.
- **Global multi-peak deconvolution (`deconvolve_peaks` / `--deconvolve`)**: solves $y(x) = c_0 + \sum_{k=1}^M f_k(x)$ simultaneously via bounded trust-region nonlinear least-squares (`scipy.optimize.least_squares`), resolving overlapping doublets/shoulders and reporting per-component relative `area_fraction` (%), global RMSE, and $R^2$.
- Supported models:
  - **Gaussian**: $\text{FWHM} = 2\sqrt{2\ln 2}\,\sigma$, $\text{Area} = A\sigma\sqrt{2\pi}$
  - **Lorentzian**: $\text{FWHM} = 2\gamma$, $\text{Area} = \pi A\gamma$
  - **Voigt**: exact Faddeeva `scipy.special.voigt_profile` + Olivero-Longbothum FWHM
- **Conservative degradation**: if nonlinear least-squares fails to converge, Lumio retains the detected apex with `model="none"` and appends a `DiagnosticWarning`.

## 4. CIE 1931 Colorimetry, Planckian CCT, CRI ($R_a$, $R_9$) & LER

- Uses the embedded CIE 1931 2° Standard Observer CMF table (`380–780 nm`) interpolated via cubic spline to 1 nm.
- Computes $(x, y)$, CIE 1976 $(u', v')$, exact Planckian-locus CCT & signed $\Delta uv$ in CIE 1960 UCS, peak/centroid/dominant wavelengths, **CIE 13.3-1995 CRI ($R_a$, $R_9$)**, **Luminous Efficacy of Radiation** ($\text{LER} = 683.002 \int S(\lambda)V(\lambda)\,d\lambda / \int S(\lambda)\,d\lambda$ in lm/W), and **excitation purity** ($p_e$).
- Verified accuracy gates:
  - CIE D65: $x = 0.3127$, $y = 0.3291$, $\text{CCT} = 6504\,\text{K}$, $R_a = 99.97$, $R_9 = 99.99$
  - 3000 K Blackbody: $R_a = 100.00$, $R_9 = 100.00$; 555 nm narrowband: $\text{LER} = 683\,\text{lm/W}$

## 5. Tauc Plot Optical Bandgap ($E_g$)

- Converts `absorbance`, `transmittance_pct`, or `transmittance_frac` spectra to $(\alpha h\nu)^n$ vs $h\nu\,[\text{eV}]$ ($n = 2$ for `direct_allowed`, $n = 1/2$ for `indirect_allowed`).
- Automatically locates the steepest high-linearity rising absorption edge and extrapolates the x-intercept $E_g$ along with fit window and $R^2$.

## 6. 2D Rotated Gaussian Laser Beam Profiling

- Initializes parameters from border background median and intensity-weighted second central moments, then runs bounded `scipy.optimize.least_squares` on a rotated elliptical 2D Gaussian.
- Reports principal-axis $1/e^2$ diameters ($4\sigma$), FWHM, ellipticity ($\sigma_{\min}/\sigma_{\max}$), orientation angle, and $R^2$ in pixels (`px`) or calibrated micrometers (`um`).

## 7. Dispersive Thin-Film Transfer-Matrix Method (TMM)

- Exact $2 \times 2$ characteristic matrix solver supporting arbitrary multi-layer stacks, scalar or wavelength-dependent complex refractive indices, oblique incidence, and `s`, `p`, or `unpolarized` polarization.
- Supports **Cauchy** ($n(\lambda) = A + B/\lambda^2 + C/\lambda^4$) and **Sellmeier** dispersion models with built-in material presets (`SiO2`, `TiO2`, `Si3N4`, `BK7`, `Si`) plus optional joint `(d, A, B)` Cauchy refinement (`--thin-film-fit-cauchy`).
