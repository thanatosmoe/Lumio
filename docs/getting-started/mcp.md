# MCP Server Setup

Lumio includes a local **Model Context Protocol (MCP)** stdio server (`lumio mcp`) so AI assistants (Claude Desktop, Cursor, Antigravity, etc.) can invoke deterministic optical parsing and physics analysis without loading raw multi-megabyte spectra into prompt context.

!!! note "Stdio Hygiene"
    When running `lumio mcp`, `stdout` is strictly reserved for JSON-RPC frames. All diagnostics and warnings are routed exclusively to `stderr`.

## Installation

```bash
pip install "lumio-optics[mcp]"
```

Lumio's MCP server supports both `mcp` 1.x (`FastMCP`) and `mcp` 2.x (`MCPServer`).

## Client Configuration

Add the following entry to your MCP client configuration (e.g., Claude Desktop `claude_desktop_config.json` or Cursor MCP settings):

```json
{
  "mcpServers": {
    "lumio": {
      "command": "uv",
      "args": ["run", "--no-sync", "--directory", "/path/to/Lumio", "lumio", "mcp"]
    }
  }
}
```

## Available Tools

| Tool Name | Purpose | Output Bounds |
| :--- | :--- | :--- |
| `lumio_inspect_file` | Sniff format, extract instrument metadata, axis units, and min/max bounds | Bounded summary (no raw arrays) |
| `lumio_analyze_spectrum` | Run baseline, smooth, peak fitting, CIE/CRI, Tauc bandgap, 2D beam, or TMM | Bounded `OpticsIR` summary dict |
| `lumio_slice_spectrum` | Inspect a specific `[x_min, x_max]` window of a 1D spectrum | Downsampled to `<= max_points` (default 200, max 1000) |
| `lumio_export_report` | Write Markdown, JSON, LaTeX, SVG, or CSV reports to disk | Returns written path, byte count, and summary |
