"""Deterministic baseline estimation and subtraction (ALS, AirPLS, ModPoly)."""

from __future__ import annotations

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

from ..errors import InsufficientSignalError
from ..schema import OpticsIR, ProvenanceStep, SignalSeries
from ._utils import require_1d_signal


def _second_diff_penalty(n: int) -> sparse.csc_matrix:
    """Construct sparse D^T D for the discrete 2nd-order difference operator in O(N) memory."""
    diags = np.array([1.0, -2.0, 1.0])
    d = sparse.diags(diags, offsets=[0, 1, 2], shape=(n - 2, n), format="csc")
    return (d.T @ d).tocsc()


def compute_als_baseline(
    y: np.ndarray,
    *,
    lam: float = 1e5,
    p: float = 0.01,
    max_iter: int = 20,
    tol: float = 1e-6,
) -> np.ndarray:
    """Asymmetric Least Squares (Eilers & Boelens 2005) baseline via sparse banded solver.

    Args:
        y: 1D intensity array (length >= 5).
        lam: Smoothness penalty parameter (> 0). Larger values yield smoother baselines.
        p: Asymmetry weight in (0, 1). Smaller values (e.g. 0.001-0.05) hug the lower envelope.
        max_iter: Maximum reweighting iterations.
        tol: Relative change stopping tolerance.
    """
    y_arr = np.asarray(y, dtype=np.float64)
    n = y_arr.size
    if n < 5:
        raise InsufficientSignalError(
            f"ALS baseline requires at least 5 points (got {n}).",
        )
    if lam <= 0:
        raise ValueError("lam must be > 0.")
    if not (0.0 < p < 1.0):
        raise ValueError("p must lie strictly in (0, 1).")

    penalty = lam * _second_diff_penalty(n)
    w = np.ones(n, dtype=np.float64)
    z = np.zeros(n, dtype=np.float64)

    for _ in range(max_iter):
        W = sparse.diags(w, offsets=0, shape=(n, n), format="csc")
        z_new = np.asarray(spsolve(W + penalty, w * y_arr), dtype=np.float64)
        diff_norm = np.linalg.norm(z_new - z)
        denom = max(np.linalg.norm(z_new), 1e-12)
        z = z_new
        w = np.where(y_arr > z, p, 1.0 - p)
        if diff_norm / denom < tol:
            break

    return z


def compute_airpls_baseline(
    y: np.ndarray,
    *,
    lam: float = 1e5,
    max_iter: int = 20,
    tol: float = 1e-3,
) -> np.ndarray:
    """Adaptive iteratively reweighted penalized least squares (Zhang et al. 2010)."""
    y_arr = np.asarray(y, dtype=np.float64)
    n = y_arr.size
    if n < 5:
        raise InsufficientSignalError(
            f"AirPLS baseline requires at least 5 points (got {n}).",
        )
    if lam <= 0:
        raise ValueError("lam must be > 0.")

    penalty = lam * _second_diff_penalty(n)
    w = np.ones(n, dtype=np.float64)
    z = np.zeros(n, dtype=np.float64)
    y_abs_sum = max(float(np.sum(np.abs(y_arr))), 1e-12)

    for iteration in range(1, max_iter + 1):
        W = sparse.diags(w, offsets=0, shape=(n, n), format="csc")
        z = np.asarray(spsolve(W + penalty, w * y_arr), dtype=np.float64)
        d = y_arr - z
        neg_mask = d < 0.0
        dssn = float(np.abs(np.sum(d[neg_mask])))
        if dssn < tol * y_abs_sum or not np.any(neg_mask):
            break
        w = np.zeros(n, dtype=np.float64)
        exp_arg = np.clip(iteration * np.abs(d[neg_mask]) / max(dssn, 1e-12), -50.0, 50.0)
        w[neg_mask] = np.exp(exp_arg)
        max_neg = float(np.max(np.abs(d[neg_mask])))
        edge_weight = float(np.exp(min(iteration * max_neg / max(dssn, 1e-12), 50.0)))
        w[0] = edge_weight
        w[-1] = edge_weight

    return z


def compute_polynomial_baseline(
    x: np.ndarray,
    y: np.ndarray,
    *,
    degree: int = 3,
    max_iter: int = 50,
    tol: float = 1e-6,
) -> np.ndarray:
    """Iteratively reweighted asymmetric polynomial baseline fit (non-destructive ModPoly)."""
    x_arr = np.asarray(x, dtype=np.float64)
    y_arr = np.asarray(y, dtype=np.float64)
    n = y_arr.size
    if degree < 0:
        raise ValueError("degree must be >= 0.")
    if n <= degree + 2:
        raise InsufficientSignalError(
            f"Polynomial baseline of degree {degree} requires at least {degree + 3} points (got {n}).",
        )

    x_min, x_max = float(np.min(x_arr)), float(np.max(x_arr))
    span = x_max - x_min
    if span <= 0.0:
        raise InsufficientSignalError("X-axis has zero span; cannot fit polynomial baseline.")
    x_norm = 2.0 * (x_arr - x_min) / span - 1.0

    # Fit directly against original y_arr using asymmetric IRLS weights so edge points
    # are never permanently clipped by tall interior peaks on early iterations.
    weights = np.ones(n, dtype=np.float64)
    z = np.zeros(n, dtype=np.float64)
    for _ in range(max_iter):
        coeffs = np.polyfit(x_norm, y_arr, deg=degree, w=weights)
        z_new = np.polyval(coeffs, x_norm)
        diff_norm = np.linalg.norm(z_new - z)
        denom = max(np.linalg.norm(z_new), 1e-12)
        z = z_new
        resid = y_arr - z
        neg_resid = resid[resid <= 0.0]
        scale = float(np.std(neg_resid)) if neg_resid.size > 2 else 0.0
        threshold = max(scale, 1e-6 * max(float(np.ptp(y_arr)), 1.0))
        weights = np.where(resid > threshold, 0.01, 1.0)
        if diff_norm / denom < tol:
            break
    return z


def apply_baseline_als(
    ir: OpticsIR,
    *,
    lam: float = 1e5,
    p: float = 0.01,
    max_iter: int = 20,
    tol: float = 1e-6,
) -> OpticsIR:
    """Subtract an Asymmetric Least Squares (ALS) baseline and record provenance."""
    sig = require_1d_signal(ir, operation="Baseline subtraction")
    y_arr = np.asarray(sig.y, dtype=np.float64)
    base = compute_als_baseline(y_arr, lam=lam, p=p, max_iter=max_iter, tol=tol)
    corrected = y_arr - base
    return _attach_baseline_result(
        ir,
        sig=sig,
        corrected=corrected,
        baseline=base,
        algorithm="als",
        params={"lam": lam, "p": p, "max_iter": max_iter, "tol": tol},
    )


def apply_baseline_airpls(
    ir: OpticsIR,
    *,
    lam: float = 1e5,
    max_iter: int = 20,
    tol: float = 1e-3,
) -> OpticsIR:
    """Subtract an AirPLS baseline and record provenance."""
    sig = require_1d_signal(ir, operation="Baseline subtraction")
    y_arr = np.asarray(sig.y, dtype=np.float64)
    base = compute_airpls_baseline(y_arr, lam=lam, max_iter=max_iter, tol=tol)
    corrected = y_arr - base
    return _attach_baseline_result(
        ir,
        sig=sig,
        corrected=corrected,
        baseline=base,
        algorithm="airpls",
        params={"lam": lam, "max_iter": max_iter, "tol": tol},
    )


def apply_baseline_polynomial(
    ir: OpticsIR,
    *,
    degree: int = 3,
    max_iter: int = 50,
    tol: float = 1e-6,
) -> OpticsIR:
    """Subtract a modified iterative polynomial baseline and record provenance."""
    sig = require_1d_signal(ir, operation="Baseline subtraction")
    x_arr = np.asarray(sig.x, dtype=np.float64)
    y_arr = np.asarray(sig.y, dtype=np.float64)
    base = compute_polynomial_baseline(x_arr, y_arr, degree=degree, max_iter=max_iter, tol=tol)
    corrected = y_arr - base
    return _attach_baseline_result(
        ir,
        sig=sig,
        corrected=corrected,
        baseline=base,
        algorithm="poly",
        params={"degree": degree, "max_iter": max_iter, "tol": tol},
    )


def _attach_baseline_result(
    ir: OpticsIR,
    *,
    sig: SignalSeries,
    corrected: np.ndarray,
    baseline: np.ndarray,
    algorithm: str,
    params: dict[str, float | int],
) -> OpticsIR:
    updated = ir.model_copy(deep=True)
    updated.processed = SignalSeries(
        x_axis=sig.x_axis,
        y_axis=sig.y_axis,
        x=sig.x,
        y=tuple(float(v) for v in corrected),
    )
    updated.baseline = tuple(float(v) for v in baseline)
    updated.provenance.append(
        ProvenanceStep(
            stage="baseline",
            algorithm=algorithm,
            params=params,
        )
    )
    return updated


__all__ = [
    "apply_baseline_airpls",
    "apply_baseline_als",
    "apply_baseline_polynomial",
    "compute_airpls_baseline",
    "compute_als_baseline",
    "compute_polynomial_baseline",
]
