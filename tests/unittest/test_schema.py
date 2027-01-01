"""Contract tests for OpticsIR v1.0 schema validation, immutability, and serialization."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from lumio.processing import apply_baseline_als, apply_smooth_savgol, convert_x_axis
from lumio.schema import (
    AxisSpec,
    DiagnosticWarning,
    InstrumentMetadata,
    OpticsIR,
    ProvenanceStep,
    SignalSeries,
    SourceInfo,
)


def _make_sample_ir(n: int = 40) -> OpticsIR:
    xs = tuple(400.0 + i * 5.0 for i in range(n))
    ys = tuple(10.0 + 100.0 * math.exp(-0.5 * ((x - 500.0) / 15.0) ** 2) for x in xs)
    return OpticsIR(
        modality="spectrum_1d",
        source=SourceInfo(
            file_name="synthetic.txt",
            reader="delimited",
            sha256="a" * 64,
            bytes=1024,
        ),
        instrument=InstrumentMetadata(
            vendor="LumioSim", model="SimSpec-1", integration_time_ms=10.0
        ),
        raw=SignalSeries(
            x_axis=AxisSpec(label="Wavelength", unit="nm", original_label="Wavelength (nm)"),
            y_axis=AxisSpec(label="Intensity", unit="counts", original_label="Counts"),
            x=xs,
            y=ys,
        ),
        provenance=[ProvenanceStep(stage="read", algorithm="delimited", params={"points": n})],
    )


def test_optics_ir_json_roundtrip() -> None:
    ir = _make_sample_ir()
    ir.warnings.append(DiagnosticWarning(code="test_warning", message="Synthetic warning"))

    raw_json = ir.model_dump_json()
    restored = OpticsIR.model_validate_json(raw_json)
    assert restored == ir
    assert restored.schema_version == "1.0"
    assert restored.raw.point_count == 40


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        AxisSpec(label="Wavelength", unit="nm", typo_field="bad")  # type: ignore[call-arg]

    with pytest.raises(ValidationError):
        InstrumentMetadata(unknown_hw_key=123)  # type: ignore[call-arg]


def test_signal_series_rejects_invalid_arrays() -> None:
    axis = AxisSpec(label="Wavelength", unit="nm")
    with pytest.raises(ValidationError):
        SignalSeries(x_axis=axis, y_axis=axis, x=(), y=())

    with pytest.raises(ValidationError):
        SignalSeries(x_axis=axis, y_axis=axis, x=(400.0, 405.0), y=(1.0,))

    with pytest.raises(ValidationError):
        SignalSeries(x_axis=axis, y_axis=axis, x=(400.0, float("nan")), y=(1.0, 2.0))

    with pytest.raises(ValidationError):
        SignalSeries(x_axis=axis, y_axis=axis, x=(400.0, 405.0), y=(1.0, float("inf")))


def test_raw_signal_immutable_across_processing_stages() -> None:
    ir = _make_sample_ir(n=50)
    orig_raw_x = ir.raw.x
    orig_raw_y = ir.raw.y

    # Direct field mutation on SignalSeries must raise ValidationError (frozen=True)
    with pytest.raises(ValidationError):
        ir.raw.x = (1.0,)  # type: ignore[misc]

    # Pipeline stages must return new OpticsIR without mutating input or ir.raw
    ir_base = apply_baseline_als(ir, lam=1e4, p=0.01)
    ir_smooth = apply_smooth_savgol(ir_base, window_length=7, polyorder=2)
    ir_ev = convert_x_axis(ir_smooth, "eV")

    assert ir.processed is None
    assert ir.baseline is None
    assert len(ir.provenance) == 1

    for stage_ir in (ir_base, ir_smooth, ir_ev):
        assert stage_ir.raw.x == orig_raw_x
        assert stage_ir.raw.y == orig_raw_y
        assert stage_ir.processed is not None

    assert [s.stage for s in ir_ev.provenance] == ["read", "baseline", "smooth", "unit_convert"]


def test_summary_dict_omits_raw_arrays() -> None:
    ir = apply_baseline_als(_make_sample_ir(n=60))
    summary = ir.to_summary_dict()

    assert "x" not in summary["raw"]
    assert "y" not in summary["raw"]
    assert summary["raw"]["point_count"] == 60
    assert summary["raw"]["x_min"] == pytest.approx(400.0)
    assert summary["has_baseline"] is True
    assert "baseline" not in summary
