"""Tests for the Lumio stdio MCP server tools and zero-stdout-pollution JSON-RPC protocol."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from lumio.mcp import (
    tool_analyze_spectrum,
    tool_export_report,
    tool_inspect_file,
    tool_slice_spectrum,
)

SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"


def test_mcp_tool_handlers_bounded_outputs(tmp_path: Path) -> None:
    led_path = str(SAMPLES_DIR / "led_ocean.txt")

    inspected = tool_inspect_file(led_path)
    assert inspected["detection"]["reader"] == "ocean_optics"
    assert "x" not in inspected["raw"]

    analyzed = tool_analyze_spectrum(led_path, baseline="als", peaks=True, colorimetry=True)
    assert "x" not in analyzed["raw"]
    assert len(analyzed["peaks"]) >= 2
    assert analyzed["colorimetry"]["cct_k"] is not None

    sliced = tool_slice_spectrum(led_path, x_min=440.0, x_max=580.0, max_points=30)
    assert sliced["returned_points"] <= 30
    assert min(sliced["x"]) >= 440.0
    assert max(sliced["x"]) <= 580.0

    out_md = tmp_path / "mcp_report.md"
    exported = tool_export_report(led_path, str(out_md), format="md", peaks=True, colorimetry=True)
    assert out_md.exists()
    assert exported["bytes"] > 100

    # Domain error returned structurally without raising
    err = tool_inspect_file(str(tmp_path / "nonexistent.jdx"))
    assert err["error"]["code"] == "file_not_found"


def test_mcp_stdio_initialize_and_tools_list_zero_stdout_pollution() -> None:
    pytest.importorskip("mcp")

    proc = subprocess.Popen(
        [sys.executable, "-m", "lumio", "mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

    def _send(obj: dict[str, object]) -> None:
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()

    def _recv() -> dict[str, object]:
        line = proc.stdout.readline()
        assert line.strip(), f"Unexpected EOF from MCP server; stderr={proc.stderr.read()!r}"
        # Every single line emitted on stdout MUST be valid JSON-RPC (zero stdout pollution!)
        return json.loads(line)

    try:
        _send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "lumio-test", "version": "0.1"},
                },
            }
        )
        r1 = _recv()
        assert r1["id"] == 1 and "result" in r1

        _send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        _send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        r2 = _recv()
        assert r2["id"] == 2
        tool_names = {t["name"] for t in r2["result"]["tools"]}  # type: ignore[index]
        assert tool_names == {
            "lumio_inspect_file",
            "lumio_analyze_spectrum",
            "lumio_slice_spectrum",
            "lumio_export_report",
        }

        _send(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "lumio_inspect_file",
                    "arguments": {"path": str(SAMPLES_DIR / "led_ocean.txt")},
                },
            }
        )
        r3 = _recv()
        assert r3["id"] == 3 and "result" in r3
        assert "ocean_optics" in json.dumps(r3["result"])
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
