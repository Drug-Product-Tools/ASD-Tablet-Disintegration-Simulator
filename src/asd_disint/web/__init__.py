"""Web routes and static asset handlers for the ASD Disintegration mode inside tabpore."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .. import __version__ as ASD_VERSION
from ..exemplar import EXEMPLARS, extract_structure_from_tabpore_run, preview_evaluate
from ..parameters import (
    EXCIPIENT_PRESETS,
    MEDIUM_PRESETS,
    PARAMETER_GROUPS,
    PARAMETERS,
    PERCOLATION_REFS,
    weight_to_volume_fractions,
)

STATIC = Path(__file__).resolve().parent / "static"


def _safe_static(rel: str) -> Path | None:
    try:
        p = (STATIC / rel).resolve()
        p.relative_to(STATIC.resolve())
        return p if p.is_file() else None
    except ValueError:
        return None


def page_disintegration(handler, q):
    handler._file(STATIC / "disintegration.html")


def static_asset(handler, q, rel: str):
    p = _safe_static(rel)
    if p is None:
        from tabpore.app.server import HTTPError

        raise HTTPError(404, "Not found")
    handler._file(p)


def api_schema(handler, q):
    """Return parameter metadata, presets, exemplars, and completed tabpore CT runs."""
    ct_runs: list[dict[str, Any]] = []
    for d in sorted(handler.ws.runs.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        info = handler.ws.run_info(d.name, full=True)
        if info and info.get("state") == "done" and info.get("summary"):
            ct_runs.append({
                "id": info["id"],
                "sample": info.get("sample") or info["id"],
                "created": info.get("created"),
                "structure": extract_structure_from_tabpore_run(info),
            })

    handler._json({
        "version": ASD_VERSION,
        "engine_mode": "design_preview",
        "groups": list(PARAMETER_GROUPS),
        "parameters": [p.to_dict() for p in PARAMETERS],
        "excipient_presets": list(EXCIPIENT_PRESETS),
        "medium_presets": list(MEDIUM_PRESETS),
        "percolation_refs": PERCOLATION_REFS,
        "exemplars": list(EXEMPLARS.values()),
        "ct_runs": ct_runs,
    })


def api_preview(handler, q):
    """Evaluate a formulation + CT structure + parameter set with the design-preview surrogate."""
    data = handler._body_json()
    # If a completed tabpore run_id is referenced and no custom structure override supplied, pull its CT metrics
    rid = data.get("run_id")
    if rid and not data.get("structure"):
        info = handler.ws.run_info(str(rid), full=True)
        if info and info.get("state") == "done":
            data = dict(data, structure=extract_structure_from_tabpore_run(info))
    result = preview_evaluate(data)
    handler._json(result)


def api_convert_formulation(handler, q):
    """Convert weight% formulation rows to true volume% + PSD asymmetry diagnostics."""
    data = handler._body_json()
    rows = data.get("formulation") or []
    if not isinstance(rows, list):
        from tabpore.app.server import HTTPError

        raise HTTPError(400, "formulation must be a list")
    converted = weight_to_volume_fractions(rows)
    phi_asd = sum(r["volume_fraction"] for r in converted if r.get("role") == "asd_polymer")
    p_c = PERCOLATION_REFS["site_sc_6"]["value"]
    handler._json({
        "formulation": converted,
        "asd_volume_fraction": round(phi_asd, 4),
        "percolation_pc": p_c,
        "asd_percolating": phi_asd >= p_c,
    })


R = re.compile
ROUTES = [
    ("GET", R(r"^/disintegration$"), page_disintegration),
    ("GET", R(r"^/asd-static/(.+)$"), static_asset),
    ("GET", R(r"^/api/asd/schema$"), api_schema),
    ("POST", R(r"^/api/asd/preview$"), api_preview),
    ("POST", R(r"^/api/asd/formulation$"), api_convert_formulation),
]
