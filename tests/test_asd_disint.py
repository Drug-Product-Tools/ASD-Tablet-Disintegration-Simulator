"""Tests for asd_disint parameter registry, conversions, exemplar surrogate, and web UI routes."""

from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import asd_disint
import tabpore
from asd_disint import (
    EXEMPLARS,
    PARAMETERS,
    ROLE_PARAM_KEYS,
    analyze_psd,
    assign_homogeneous_phases,
    calibrate_k_gel,
    load_or_build_ct_volume,
    preview_evaluate,
    render_parameters_markdown,
    simulate_disintegration,
    weight_to_volume_fractions,
)
from tabpore.app.server import make_server


def test_package_imports_alongside_tabpore():
    assert asd_disint.__version__
    assert tabpore.__version__


def test_parameters_registry_and_docs_in_sync():
    keys = [p.key for p in PARAMETERS]
    assert len(keys) == len(set(keys))
    for p in PARAMETERS:
        assert p.min <= p.default <= p.max
        assert p.step > 0
        if p.lit_range is not None:
            assert p.min <= p.lit_range[0] <= p.lit_range[1] <= p.max

    for role, rkeys in ROLE_PARAM_KEYS.items():
        assert len(rkeys) >= 1
        for k in rkeys:
            assert k in keys, f"{k} for role {role} missing from PARAMETERS"

    doc = Path(__file__).resolve().parents[1] / "docs" / "asd_literature" / "parameters.md"
    assert doc.is_file()
    assert doc.read_text(encoding="utf-8") == render_parameters_markdown()


def test_weight_to_volume_dense_filler_effect():
    # Dense DCP (2.46 g/cm3) at 40% w/w occupies much less than 40% true volume next to ASD (1.20 g/cm3)
    rows = weight_to_volume_fractions([
        {"name": "ASD", "role": "asd_polymer", "weight_pct": 60.0, "true_density_g_cm3": 1.20},
        {"name": "DCP", "role": "filler_insoluble", "weight_pct": 40.0, "true_density_g_cm3": 2.46},
    ])
    assert rows[0]["volume_pct"] > 74.0
    assert rows[1]["volume_pct"] < 26.0
    assert pytest.approx(rows[0]["volume_pct"] + rows[1]["volume_pct"], abs=0.05) == 100.0


def test_psd_lognormal_and_asymmetry_flag():
    sym = analyze_psd(30.0, 60.0, 120.0)
    assert sym["valid"] and not sym["asymmetric"]
    asym = analyze_psd(10.0, 50.0, 70.0)  # 50/10=5.0 vs 70/50=1.4 -> ratio 3.57 > 1.5
    assert asym["valid"] and asym["asymmetric"]


def test_exemplar_ordering_and_bottleneck_ranking():
    assert "exemplar_scan_a" in EXEMPLARS
    assert "exemplar_scan_b" in EXEMPLARS
    assert "exemplar_hpmc_66" in EXEMPLARS
    a = preview_evaluate({"exemplar_id": "exemplar_scan_a"})
    b = preview_evaluate({"exemplar_id": "exemplar_scan_b"})
    assert a["engine_mode"] == "design_preview"
    # Validation ordering: Scan A (25% laser, more porous & weaker) faster than Scan B (40%/55% laser)
    assert a["predicted_time"]["median_s"] < b["predicted_time"]["median_s"]
    assert a["bottlenecks"][0]["id"] == "polymer_gel"
    assert b["bottlenecks"][0]["id"] == "polymer_gel"
    assert sum(x["share_pct"] for x in a["bottlenecks"]) == 100

    # Adding virtual CCS + kosmotropic salt rescues gel lock
    rescued = preview_evaluate({
        "exemplar_id": "exemplar_scan_a",
        "params": {"whatif_ccs_pct": 4.0, "whatif_salt_pct": 4.0},
    })
    assert rescued["predicted_time"]["median_s"] < a["predicted_time"]["median_s"] * 0.4
    assert rescued["diagnostics"]["salt_suppression_pct"] > 20.0


def test_3d_ca_engine_ordering_voxel_blending_and_calibration():
    # 1. Scan A vs Scan B ordering in the real 3D micro-CT voxel CA engine
    res_a = simulate_disintegration({"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 25.0}})
    res_b = simulate_disintegration({"exemplar_id": "exemplar_scan_b", "structure": {"sim_voxel_um": 25.0}})
    assert res_a["engine_mode"] == "ca_3d_v1"
    assert res_a["predicted_time"]["median_s"] < res_b["predicted_time"]["median_s"]
    assert res_a["bottlenecks"][0]["id"] == "polymer_gel"
    assert res_b["bottlenecks"][0]["id"] == "polymer_gel"
    assert len(res_a["top5_param_keys"]) == 5

    # Verify 3D CA snapshot payload decodes cleanly
    ca = res_a["ca_3d"]
    assert ca["n_voxels"] > 500
    assert len(base64.b64decode(ca["coords_b64"])) == ca["n_voxels"] * 3
    assert len(base64.b64decode(ca["phases_b64"])) == ca["n_voxels"]
    assert len(ca["frames"]) == 16
    assert len(base64.b64decode(ca["frames"][0]["states_b64"])) == ca["n_voxels"]

    # 2. Voxel-size homogeneous blend transitions on 5-component HPMC ASD (10 um vs 100 um)
    ex_h = EXEMPLARS["exemplar_hpmc_66"]
    labels, _ = load_or_build_ct_volume(ex_h["structure"], grid_xy=18, seed=42)
    fine = assign_homogeneous_phases(labels, ex_h["formulation"], sim_voxel_um=10.0, seed=42)
    coarse = assign_homogeneous_phases(labels, ex_h["formulation"], sim_voxel_um=100.0, seed=42)
    assert fine["blend_mode"] == "hybrid_resolved_and_subvoxel"
    assert len(fine["resolved"]) == 4 and len(fine["subvoxel"]) == 1
    assert coarse["blend_mode"] == "homogenized_effective_medium"
    assert len(coarse["resolved"]) == 0 and len(coarse["subvoxel"]) == 5
    assert fine["asd_percolating_3d"] is True

    # 3. CCS + KCl rescue on Scan A dramatically lowers disintegration time
    res_rescue = simulate_disintegration({
        "exemplar_id": "exemplar_scan_a",
        "structure": {"sim_voxel_um": 25.0},
        "params": {"whatif_ccs_pct": 4.0, "whatif_salt_pct": 4.0},
    })
    assert res_rescue["predicted_time"]["median_s"] < res_a["predicted_time"]["median_s"] * 0.4

    # 4. Phase 2 USP calibration of k_gel
    cal = calibrate_k_gel({"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 25.0}}, target_time_min=10.0)
    assert 0.1 <= cal["fitted_k_gel_um_s05"] <= 20.0
    assert abs(cal["residual_min"]) < 1.5


class _Client:
    def __init__(self, srv):
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())

    def __call__(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=30) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)
        except urllib.error.HTTPError as e:
            return e.code, e.read()


def test_disintegration_web_routes_and_security(tmp_path):
    srv = make_server(tmp_path / "ws", port=8871)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    t.start()
    c = _Client(srv)
    try:
        # Must respect tabpore session auth
        assert c("GET", "/disintegration")[0] == 403
        assert c("GET", "/api/asd/schema")[0] == 403
        assert c("POST", "/api/asd/simulate", {"exemplar_id": "exemplar_scan_a"})[0] == 403

        # Authenticate via tabpore key
        st, _ = c("GET", f"/?key={srv.ws.token}")
        assert st == 200

        st, html = c("GET", "/disintegration")
        assert st == 200 and b"What limits disintegration" in html
        assert b"Top 5 Highest-Impact Parameters" in html
        assert c("GET", "/asd-static/disintegration.css")[0] == 200
        assert c("GET", "/asd-static/disintegration.js")[0] == 200
        # Path traversal blocked
        assert c("GET", "/asd-static/../__init__.py")[0] == 404

        st, schema = c("GET", "/api/asd/schema")
        assert st == 200
        assert schema["engine_mode"] == "ca_3d_v1"
        assert len(schema["parameters"]) == len(PARAMETERS)
        assert len(schema["exemplars"]) == 3
        assert "_tablet_medium" in schema["role_param_keys"]

        st, sim = c("POST", "/api/asd/simulate", {"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 50.0}})
        assert st == 200
        assert sim["engine_mode"] == "ca_3d_v1"
        assert sim["bottlenecks"][0]["id"] == "polymer_gel"
        assert len(sim["top5_param_keys"]) == 5

        st, cal = c("POST", "/api/asd/calibrate", {"exemplar_id": "exemplar_scan_a", "target_time_min": 12.0})
        assert st == 200 and cal["fitted_k_gel_um_s05"] > 0

        st, prev = c("POST", "/api/asd/preview", {"exemplar_id": "exemplar_scan_a"})
        assert st == 200 and prev["bottlenecks"][0]["id"] == "polymer_gel"

        st, conv = c("POST", "/api/asd/formulation", {
            "formulation": [
                {"name": "ASD", "role": "asd_polymer", "weight_pct": 70, "true_density_g_cm3": 1.2},
                {"name": "MCC", "role": "filler_insoluble", "weight_pct": 30, "true_density_g_cm3": 1.56},
            ]
        })
        assert st == 200 and conv["asd_percolating"] is True
    finally:
        srv.jobs.shutdown()
        srv.shutdown()
        srv.server_close()
