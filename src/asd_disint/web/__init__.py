"""Web routes and static asset handlers for the ASD Disintegration mode inside tabpore."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .. import __version__ as ASD_VERSION
from ..engine import calibrate_k_gel, preview_ct_tablet, simulate_disintegration
from ..exemplar import EXEMPLARS, extract_structure_from_tabpore_run, preview_evaluate
from ..export3d import build_3d_export_zip
from ..parameters import (
    EXCIPIENT_PRESETS,
    MEDIUM_PRESETS,
    PARAMETER_GROUPS,
    PARAMETERS,
    PERCOLATION_REFS,
    ROLE_PARAM_KEYS,
    parse_empirical_psd,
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


def _read_run_summary(res_dir: Path | None) -> dict[str, Any] | None:
    if res_dir is None:
        return None
    sp = res_dir / "summary.json"
    if not sp.is_file():
        return None
    try:
        return json.loads(sp.read_text(encoding="utf-8"))
    except Exception:
        return None


def _resolve_run_context(handler, data: dict[str, Any]) -> tuple[dict[str, Any], Path | None, Path | None]:
    """Resolve optional tabpore ``run_id`` into extracted CT structure, ``labels.npy`` path,
    and ``viewer/`` directory holding the segmented 3D CT label atlas."""
    rid = data.get("run_id")
    labels_path: Path | None = None
    viewer_dir: Path | None = None
    if rid:
        info = handler.ws.run_info(str(rid), full=False)
        res_dir = handler.ws.results_dir(str(rid))
        if not info or info.get("state") != "done" or res_dir is None:
            from tabpore.app.server import HTTPError

            raise HTTPError(404, f"Completed micro-CT run '{rid}' not found")
        summary = _read_run_summary(res_dir)
        if not data.get("structure") and summary:
            data = dict(data, structure=extract_structure_from_tabpore_run(info, summary))
        vdir = res_dir / "viewer"
        if (vdir / "meta.json").is_file():
            viewer_dir = vdir
        run_dir = handler.ws.runs / str(rid)
        for cand in (run_dir / "_work" / "labels.npy", res_dir / "labels.npy", run_dir / "labels.npy"):
            if cand.is_file():
                labels_path = cand
                break
    return data, labels_path, viewer_dir


def _validate_formulation_payload(data: dict[str, Any]) -> None:
    """Reject explicitly invalid formulation payloads (empty, zero weight, or inverted D10/D50/D90)."""
    if "formulation" not in data or data["formulation"] is None:
        return
    from tabpore.app.server import HTTPError

    rows = data["formulation"]
    if not isinstance(rows, list) or len(rows) == 0:
        raise HTTPError(400, "Formulation must contain at least one component")
    tot_w = 0.0
    for idx, r in enumerate(rows):
        if not isinstance(r, dict):
            raise HTTPError(400, f"Formulation row {idx + 1} must be an object")
        w = float(r.get("weight_pct") or 0.0)
        if w < 0:
            raise HTTPError(400, f"Component '{r.get('name') or idx + 1}' has negative weight_pct")
        tot_w += w
        if not (isinstance(r.get("psd_bins"), list) and len(r["psd_bins"]) >= 2):
            d10 = r.get("d10_um")
            d50 = r.get("d50_um")
            d90 = r.get("d90_um")
            if d10 is not None and d50 is not None and float(d10) > float(d50) + 1e-9:
                raise HTTPError(400, f"Invalid PSD for '{r.get('name') or idx + 1}': D10 ({d10}) must be ≤ D50 ({d50})")
            if d50 is not None and d90 is not None and float(d50) > float(d90) + 1e-9:
                raise HTTPError(400, f"Invalid PSD for '{r.get('name') or idx + 1}': D50 ({d50}) must be ≤ D90 ({d90})")
    if tot_w <= 0.0:
        raise HTTPError(400, "Total formulation weight_pct must be greater than 0%")


def page_disintegration(handler, q):
    handler._file(STATIC / "disintegration.html")


def static_asset(handler, q, rel: str):
    p = _safe_static(rel)
    if p is None:
        from tabpore.app.server import HTTPError

        raise HTTPError(404, "Not found")
    handler._file(p)


def api_schema(handler, q):
    """Return parameter metadata, role mappings, presets, exemplars, and completed tabpore CT runs."""
    ct_runs: list[dict[str, Any]] = []
    for d in sorted(handler.ws.runs.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        info = handler.ws.run_info(d.name, full=False)
        if not info or info.get("state") != "done":
            continue
        res_dir = handler.ws.results_dir(d.name)
        summary = _read_run_summary(res_dir)
        if summary:
            ct_runs.append({
                "id": info["id"],
                "sample": info.get("sample") or summary.get("sample") or info["id"],
                "created": info.get("created") or summary.get("created_utc"),
                "has_real_ct_volume": bool(info.get("viewer")),
                "structure": extract_structure_from_tabpore_run(info, summary),
            })

    handler._json({
        "version": ASD_VERSION,
        "engine_mode": "ca_3d_v1",
        "groups": list(PARAMETER_GROUPS),
        "parameters": [p.to_dict() for p in PARAMETERS],
        "role_param_keys": {k: list(v) for k, v in ROLE_PARAM_KEYS.items()},
        "excipient_presets": list(EXCIPIENT_PRESETS),
        "medium_presets": list(MEDIUM_PRESETS),
        "percolation_refs": PERCOLATION_REFS,
        "exemplars": list(EXEMPLARS.values()),
        "ct_runs": ct_runs,
    })


def api_ct_preview(handler, q):
    """Return the full voxelized 3D micro-CT tablet and PSD phase mapping for Tab 1 preview."""
    data = handler._body_json()
    _validate_formulation_payload(data)
    data, labels_path, viewer_dir = _resolve_run_context(handler, data)
    result = preview_ct_tablet(data, labels_path=labels_path, viewer_dir=viewer_dir)
    handler._json(result)


def api_simulate(handler, q):
    """Run the 3D micro-CT voxel CA disintegration simulation + knock-out ranking + Top-5 sensitivity."""
    import uuid

    data = handler._body_json()
    _validate_formulation_payload(data)
    data, labels_path, viewer_dir = _resolve_run_context(handler, data)
    result = simulate_disintegration(data, labels_path=labels_path, viewer_dir=viewer_dir)
    sim_id = uuid.uuid4().hex[:12]
    _cache_sim_result(sim_id, result)
    result = dict(result, sim_id=sim_id)
    handler._json(result)


def api_calibrate(handler, q):
    """Fit open gel growth rate k_gel to match an experimental USP disintegration time (minutes)."""
    data = handler._body_json()
    _validate_formulation_payload(data)
    target_min = data.get("target_time_min")
    if target_min is None:
        from tabpore.app.server import HTTPError

        raise HTTPError(400, "target_time_min is required")
    data, labels_path, viewer_dir = _resolve_run_context(handler, data)
    result = calibrate_k_gel(data, float(target_min), labels_path=labels_path, viewer_dir=viewer_dir)
    handler._json(result)


def api_parse_psd(handler, q):
    """Parse raw two-column CSV/TSV volume PSD data (diameter_um, vol_pct) into normalized bins + D10/D50/D90."""
    data = handler._body_json()
    raw_bins = data.get("psd_bins")
    if not raw_bins and isinstance(data.get("text"), str):
        parsed = []
        for line in data["text"].splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = re.split(r"[\s,;]+", line)
            if len(parts) >= 2:
                try:
                    parsed.append({"d_um": float(parts[0]), "vol_pct": float(parts[1])})
                except ValueError:
                    continue
        raw_bins = parsed
    emp = parse_empirical_psd(raw_bins or [])
    if emp is None:
        from tabpore.app.server import HTTPError

        raise HTTPError(400, "Provide at least 2 valid (diameter_um, volume_pct) rows")
    handler._json(emp)


def api_attach_ct_run(handler, q):
    """Attach an existing completed tabpore results folder (containing summary.json and viewer/)
    to the workspace so its real 3D micro-CT volume can drive disintegration predictions."""
    from tabpore.app.server import HTTPError, add_results_folder

    data = handler._body_json()
    folder = str(data.get("folder") or "").strip()
    if not folder:
        raise HTTPError(400, "Provide the path to a completed tabpore results folder (containing summary.json)")
    try:
        rid = add_results_folder(handler.ws, Path(folder))
    except FileNotFoundError as exc:
        raise HTTPError(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPError(400, str(exc)) from exc

    info = handler.ws.run_info(rid, full=False) or {"id": rid, "state": "done"}
    res_dir = handler.ws.results_dir(rid)
    summary = _read_run_summary(res_dir)
    if not summary:
        raise HTTPError(400, "Attached folder has unreadable summary.json")
    handler._json({
        "id": rid,
        "sample": info.get("sample") or summary.get("sample") or rid,
        "created": info.get("created") or summary.get("created_utc"),
        "has_real_ct_volume": bool(info.get("viewer")),
        "structure": extract_structure_from_tabpore_run(info, summary),
    })


def api_run_demo_ct(handler, q):
    """Run tabpore's real 3D segmentation + viewer export on a built-in synthetic micro-CT tablet
    and register it in the workspace so users can test a real segmented CT scan immediately."""
    from datetime import datetime

    from tabpore.app.server import write_json
    from tabpore.config import Config
    from tabpore.pipeline import analyze
    from tabpore.synthetic import make_tablet_phantom
    from tabpore.viewer_data import export_viewer

    sample = "demo_ct_tablet"
    rid = handler.ws.new_run_id(sample)
    run_dir = handler.ws.runs / rid
    run_dir.mkdir(parents=True, exist_ok=True)

    ph = make_tablet_phantom("small", porosity=0.16, voxel_size_um=20.0, seed=11)
    cfg = Config(voxel_size_um=20.0, psd=False, network=False, viewer_data=True)
    res = analyze(ph.volume, cfg, voxel_size_um=20.0)
    summary = res.summary(sample)
    write_json(run_dir / "summary.json", summary)
    export_viewer(res, run_dir / "viewer", sample=sample)
    write_json(run_dir / "job.json", {
        "id": rid,
        "sample": sample,
        "created": datetime.now().isoformat(timespec="seconds"),
        "input": {"path": "built-in tabpore CT phantom"},
    })
    write_json(run_dir / "status.json", {
        "state": "done",
        "result": {
            "total_percent": summary["porosity"]["total_percent"],
            "open_percent": summary["porosity"]["open_percent"],
            "closed_percent": summary["porosity"]["closed_percent"],
            "voxel_size_um": summary["voxel_size_um"],
            "runtime_s": summary["runtime_s"],
        },
    })
    info = handler.ws.run_info(rid, full=False) or {"id": rid, "state": "done", "viewer": True}
    handler._json({
        "id": rid,
        "sample": sample,
        "created": info.get("created"),
        "has_real_ct_volume": bool(info.get("viewer")),
        "structure": extract_structure_from_tabpore_run(info, summary),
    })


def api_preview(handler, q):
    """Evaluate a formulation + CT structure + parameter set with the fast scaling surrogate."""
    data = handler._body_json()
    data, _, _ = _resolve_run_context(handler, data)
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


_SIM_CACHE: dict[str, dict[str, Any]] = {}
_SIM_CACHE_ORDER: list[str] = []


def _cache_sim_result(sim_id: str, result: dict[str, Any]) -> None:
    _SIM_CACHE[sim_id] = result
    _SIM_CACHE_ORDER.append(sim_id)
    while len(_SIM_CACHE_ORDER) > 6:
        old = _SIM_CACHE_ORDER.pop(0)
        _SIM_CACHE.pop(old, None)


def api_export_3d(handler, q):
    """Export the full 3D/4D simulation bundle (.zip: ParaView .pvd/.vti, ImageJ 4D TIFF, NumPy, CSV)."""
    data = handler._body_json()
    payload = data.get("payload") if isinstance(data.get("payload"), dict) else data
    sim_id = data.get("sim_id")
    result = _SIM_CACHE.get(str(sim_id)) if sim_id else None
    if result is None:
        result = data.get("result")
    if not isinstance(result, dict) or not result.get("ca_3d"):
        payload, labels_path, viewer_dir = _resolve_run_context(handler, payload)
        result = simulate_disintegration(payload, labels_path=labels_path, viewer_dir=viewer_dir)

    zbytes = build_3d_export_zip(result, payload=payload)
    raw_name = str((result.get("structure") or {}).get("source_label") or "asd_disintegration")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("_")[:48] or "asd_disintegration"
    dx = float((result.get("structure") or {}).get("sim_voxel_um") or 25.0)
    dx_lbl = f"{dx:g}".replace(".", "p") if dx < 1.0 else f"{dx:g}"
    fname = f"{slug}_{dx_lbl}um_3d_simulation.zip"
    handler._send(200, zbytes, "application/zip", {"Content-Disposition": f'attachment; filename="{fname}"'})


R = re.compile
ROUTES = [
    ("GET", R(r"^/disintegration$"), page_disintegration),
    ("GET", R(r"^/asd-static/(.+)$"), static_asset),
    ("GET", R(r"^/api/asd/schema$"), api_schema),
    ("POST", R(r"^/api/asd/ct_preview$"), api_ct_preview),
    ("POST", R(r"^/api/asd/attach_ct_run$"), api_attach_ct_run),
    ("POST", R(r"^/api/asd/run_demo_ct$"), api_run_demo_ct),
    ("POST", R(r"^/api/asd/simulate$"), api_simulate),
    ("POST", R(r"^/api/asd/export_3d$"), api_export_3d),
    ("POST", R(r"^/api/asd/calibrate$"), api_calibrate),
    ("POST", R(r"^/api/asd/parse_psd$"), api_parse_psd),
    ("POST", R(r"^/api/asd/preview$"), api_preview),
    ("POST", R(r"^/api/asd/formulation$"), api_convert_formulation),
]
