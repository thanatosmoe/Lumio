"""Integration tests for the offline local FastAPI WebUI."""

from __future__ import annotations

from pathlib import Path

import pytest

fastapi_testclient = pytest.importorskip("fastapi.testclient")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from lumio.webui import create_app  # noqa: E402

SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"


def test_webui_offline_routes_and_analysis() -> None:
    client = TestClient(create_app(samples_dir=SAMPLES_DIR))

    # 1. Root HTML contains zero external CDN scripts
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "Lumio" in r_index.text
    assert "cdn." not in r_index.text.lower()
    assert "https://" not in r_index.text.lower()

    # 2. Health, readers, samples
    assert client.get("/api/health").json()["status"] == "ok"
    readers = client.get("/api/readers").json()
    assert any(r["id"] == "ocean_optics" for r in readers)
    samples = client.get("/api/samples").json()
    assert any(s["name"] == "led_ocean.txt" for s in samples)

    # 3. Analyze built-in sample with ALS + peaks + CIE
    r_sample = client.post(
        "/api/analyze",
        data={
            "sample_name": "led_ocean.txt",
            "baseline": "als",
            "find_peaks": "true",
            "peak_model": "gaussian",
            "colorimetry": "true",
        },
    )
    assert r_sample.status_code == 200
    body = r_sample.json()
    assert body["summary"]["source"]["reader"] == "ocean_optics"
    assert len(body["summary"]["peaks"]) >= 2
    assert body["summary"]["colorimetry"]["cct_k"] is not None
    assert "<svg" in body["exports"]["svg"]
    assert r"\toprule" in body["exports"]["latex"]

    # 4. Upload raw file via multipart/form-data
    raw_bytes = (SAMPLES_DIR / "uvvis_bandgap.csv").read_bytes()
    r_upload = client.post(
        "/api/analyze",
        files={"file": ("uvvis_bandgap.csv", raw_bytes, "text/csv")},
        data={"bandgap": "direct_allowed"},
    )
    assert r_upload.status_code == 200
    bg = r_upload.json()["summary"]["bandgap"]
    assert bg is not None
    assert abs(bg["eg_ev"] - 2.40) < 0.05

    # 5. Domain error returns clean HTTP 422 structured LumioError
    r_err = client.post(
        "/api/analyze",
        files={"file": ("bad.json", b'{"not": "spectrum"}', "application/json")},
    )
    assert r_err.status_code == 422
    assert r_err.json()["error"]["code"] == "unsupported_format"
