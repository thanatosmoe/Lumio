"""Optional stdio MCP server package for Lumio ([mcp] extra)."""

from __future__ import annotations

from .server import (
    create_mcp_server,
    run_mcp_stdio,
    tool_analyze_spectrum,
    tool_export_report,
    tool_inspect_file,
    tool_slice_spectrum,
)

__all__ = [
    "create_mcp_server",
    "run_mcp_stdio",
    "tool_analyze_spectrum",
    "tool_export_report",
    "tool_inspect_file",
    "tool_slice_spectrum",
]
