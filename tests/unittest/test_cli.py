"""End-to-end CLI contract tests using Typer CliRunner."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from lumio.cli import app

runner = CliRunner()
SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"


def test_cli_readers_and_version() -> None:
    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert "lumio" in res_ver.stdout

    res = runner.invoke(app, ["readers", "--json"])
    assert res.exit_code == 0
    items = json.loads(res.stdout)
    ids = [item["id"] for item in items]
    assert "ocean_optics" in ids and "jcamp" in ids and "spc" in ids


def test_cli_inspect_json() -> None:
    res = runner.invoke(app, ["inspect", str(SAMPLES_DIR / "led_ocean.txt"), "--json"])
    assert res.exit_code == 0
    payload = json.loads(res.stdout)
    assert payload["detection"]["reader"] == "ocean_optics"
    assert payload["raw"]["point_count"] == 201
    assert "x" not in payload["raw"]


def test_cli_parse_end_to_end_markdown_svg_json_latex(tmp_path: Path) -> None:
    md_out = tmp_path / "report.md"
    res_md = runner.invoke(
        app,
        [
            "parse",
            str(SAMPLES_DIR / "led_ocean.txt"),
            "--baseline",
            "als",
            "--peaks",
            "--cie",
            "-o",
            str(md_out),
        ],
    )
    assert res_md.exit_code == 0
    md_text = md_out.read_text(encoding="utf-8")
    assert "Lumio Analysis Report" in md_text
    assert "CIE 1931" in md_text

    svg_out = tmp_path / "led.svg"
    res_svg = runner.invoke(
        app,
        [
            "parse",
            str(SAMPLES_DIR / "led_ocean.txt"),
            "--peaks",
            "--cie",
            "-o",
            str(svg_out),
        ],
    )
    assert res_svg.exit_code == 0
    assert "<svg" in svg_out.read_text(encoding="utf-8")

    json_out = tmp_path / "led_summary.json"
    res_json = runner.invoke(
        app,
        [
            "parse",
            str(SAMPLES_DIR / "led_ocean.txt"),
            "--peaks",
            "--summary-only",
            "-o",
            str(json_out),
        ],
    )
    assert res_json.exit_code == 0
    obj = json.loads(json_out.read_text(encoding="utf-8"))
    assert "x" not in obj["raw"]
    assert len(obj["peaks"]) >= 2

    tex_out = tmp_path / "bandgap.tex"
    res_tex = runner.invoke(
        app,
        [
            "parse",
            str(SAMPLES_DIR / "uvvis_bandgap.csv"),
            "--bandgap",
            "direct_allowed",
            "-o",
            str(tex_out),
        ],
    )
    assert res_tex.exit_code == 0
    assert r"\toprule" in tex_out.read_text(encoding="utf-8")


def test_cli_convert_spc_to_csv_ev(tmp_path: Path) -> None:
    csv_out = tmp_path / "ftir_ev.csv"
    res = runner.invoke(
        app,
        [
            "convert",
            str(SAMPLES_DIR / "ftir_sample.spc"),
            "-o",
            str(csv_out),
            "--x-unit",
            "eV",
        ],
    )
    assert res.exit_code == 0
    lines = csv_out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("Photon Energy (eV)")
    assert len(lines) > 100


def test_cli_error_exit_code_one(tmp_path: Path) -> None:
    res = runner.invoke(app, ["inspect", str(tmp_path / "missing.jdx")])
    assert res.exit_code == 1
    assert "file_not_found" in res.output
