"""Architecture guard tests ensuring zero import-time side effects and lazy optional dependencies."""

from __future__ import annotations

import subprocess
import sys

FORBIDDEN_ON_IMPORT = (
    "matplotlib",
    "fastapi",
    "uvicorn",
    "gradio",
    "mcp",
    "PIL",
    "tifffile",
    "torch",
    "typer",
)


def test_import_lumio_has_no_heavy_or_optional_side_effects() -> None:
    check_code = (
        "import sys, lumio; "
        f"forbidden = {FORBIDDEN_ON_IMPORT!r}; "
        "loaded = [m for m in forbidden if m in sys.modules]; "
        "assert not loaded, f'Unexpectedly imported on import lumio: {loaded}'; "
        "assert hasattr(lumio, '__all__') and 'parse' in lumio.__all__"
    )
    proc = subprocess.run(
        [sys.executable, "-c", check_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
