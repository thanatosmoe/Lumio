"""Compact and full OpticsIR JSON serialization."""

from __future__ import annotations

import json

from ..schema import OpticsIR


def render_json(
    ir: OpticsIR,
    *,
    include_arrays: bool = True,
    indent: int = 2,
) -> str:
    """Serialize an ``OpticsIR`` instance to deterministic UTF-8 JSON.

    Args:
        ir: Target ``OpticsIR`` object.
        include_arrays: If ``False``, omits raw/processed numeric arrays and outputs
            the bounded AI-safe summary representation.
        indent: JSON indentation spaces (use ``None`` for single-line compact output).
    """
    payload = ir.model_dump(mode="json") if include_arrays else ir.to_summary_dict()
    return json.dumps(payload, indent=indent, ensure_ascii=False)


__all__ = ["render_json"]
