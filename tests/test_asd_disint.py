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
    load_tabpore_viewer_labels,
    parse_empirical_psd,
    preview_ct_tablet,
    preview_evaluate,
    psd_volume_distribution,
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


def test_psd_lognormal_and_empirical_volume_distribution():
    sym = analyze_psd(30.0, 60.0, 120.0)
    assert sym["valid"] and not sym["asymmetric"]
    asym = analyze_psd(10.0, 50.0, 70.0)  # 50/10=5.0 vs 70/50=1.4 -> ratio 3.57 > 1.5
    assert asym["valid"] and asym["asymmetric"]

    # Split log-normal continuous resolved fraction drops smoothly with coarser voxel size
    comp = {"d10_um": 38.0, "d50_um": 81.2, "d90_um": 155.0}
    p10 = psd_volume_distribution(comp, 10.0)
    p50 = psd_volume_distribution(comp, 50.0)
    p100 = psd_volume_distribution(comp, 100.0)
    assert p10["f_resolved"] > 0.95
    assert 0.45 < p50["f_resolved"] < 0.75
    assert p100["f_resolved"] < 0.25
    assert pytest.approx(p50["f_resolved"] + p50["f_subvoxel"], abs=1e-4) == 1.0

    # Empirical bimodal PSD bins
    emp = parse_empirical_psd([
        {"d_um": 15.0, "vol_pct": 30.0},
        {"d_um": 45.0, "vol_pct": 20.0},
        {"d_um": 120.0, "vol_pct": 50.0},
    ])
    assert emp is not None and emp["d10_um"] < emp["d50_um"] < emp["d90_um"]
    pe = psd_volume_distribution({"psd_bins": emp["bins"]}, 50.0)
    assert pe["source"] == "empirical_psd"
    assert pytest.approx(pe["f_resolved"], abs=1e-3) == 0.5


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


def test_3d_ca_engine_ordering_psd_blending_and_calibration():
    # 1. Scan A vs Scan B ordering in the real 3D micro-CT voxel CA engine
    res_a = simulate_disintegration({"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 25.0}})
    res_b = simulate_disintegration({"exemplar_id": "exemplar_scan_b", "structure": {"sim_voxel_um": 25.0}})
    assert res_a["engine_mode"] == "ca_3d_v1"
    assert res_a["predicted_time"]["median_s"] < res_b["predicted_time"]["median_s"]
    assert res_a["bottlenecks"][0]["id"] == "polymer_gel"
    assert res_b["bottlenecks"][0]["id"] == "polymer_gel"
    assert len(res_a["top5_param_keys"]) == 5

    # Verify full-tablet 3D CA snapshot payload + raw CT labels decode cleanly
    ca = res_a["ca_3d"]
    assert ca["n_voxels"] > 5000
    assert len(base64.b64decode(ca["coords_b64"])) == ca["n_voxels"] * 3
    assert len(base64.b64decode(ca["ct_labels_b64"])) == ca["n_voxels"]
    assert len(base64.b64decode(ca["phases_b64"])) == ca["n_voxels"]
    assert len(ca["frames"]) == 16
    assert len(base64.b64decode(ca["frames"][0]["states_b64"])) == ca["n_voxels"]

    # 2. Continuous volume-PSD split across voxel sizes (10 um vs 100 um) on 5-component HPMC ASD
    ex_h = EXEMPLARS["exemplar_hpmc_66"]
    labels, _ = load_or_build_ct_volume(ex_h["structure"], grid_xy=20, seed=42)
    fine = assign_homogeneous_phases(labels, ex_h["formulation"], sim_voxel_um=10.0, seed=42)
    coarse = assign_homogeneous_phases(labels, ex_h["formulation"], sim_voxel_um=100.0, seed=42)
    assert fine["resolved_vol_pct"] > 90.0
    assert coarse["subvoxel_vol_pct"] > 80.0
    assert fine["asd_percolating_3d"] is True

    # 3. Fast full-tablet CT preview for Tab 1
    pv = preview_ct_tablet({"exemplar_id": "exemplar_hpmc_66", "structure": {"sim_voxel_um": 25.0}})
    assert pv["tablet_3d"]["n_voxels"] > 5000
    assert pv["ct_stats"]["open_pore_pct"] > 0

    # 4. CCS + KCl rescue on Scan A dramatically lowers disintegration time
    res_rescue = simulate_disintegration({
        "exemplar_id": "exemplar_scan_a",
        "structure": {"sim_voxel_um": 25.0},
        "params": {"whatif_ccs_pct": 4.0, "whatif_salt_pct": 4.0},
    })
    assert res_rescue["predicted_time"]["median_s"] < res_a["predicted_time"]["median_s"] * 0.4

    # 5. Phase 2 USP calibration of k_gel
    cal = calibrate_k_gel({"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 25.0}}, target_time_min=10.0)
    assert 0.1 <= cal["fitted_k_gel_um_s05"] <= 20.0
    assert abs(cal["residual_min"]) < 1.5


def test_real_tabpore_viewer_ct_volume_loader(tmp_path):
    """Verify a real tabpore segmentation exported to viewer/ drives the 3D disintegration engine."""
    from tabpore.config import Config
    from tabpore.pipeline import analyze
    from tabpore.synthetic import make_tablet_phantom
    from tabpore.viewer_data import export_viewer

    ph = make_tablet_phantom("small", porosity=0.15, voxel_size_um=20.0, seed=7)
    cfg = Config(voxel_size_um=20.0, psd=False, network=False, viewer_data=True)
    res = analyze(ph.volume, cfg, voxel_size_um=20.0)
    vdir = tmp_path / "viewer"
    export_viewer(res, vdir, sample="synthetic_ct")

    loaded = load_tabpore_viewer_labels(vdir)
    assert loaded is not None
    vol, disp_um = loaded
    assert vol.ndim == 3 and disp_um >= 20.0
    assert (vol == 1).any() and (vol == 2).any()

    sim = simulate_disintegration({"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 25.0}}, viewer_dir=vdir)
    assert sim["ct_origin"] == "tabpore_real_ct"
    assert "Real tabpore micro-CT volume" in sim["engine_notice"]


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
        assert c("POST", "/api/asd/ct_preview", {"exemplar_id": "exemplar_scan_a"})[0] == 403

        # Authenticate via tabpore key
        st, _ = c("GET", f"/?key={srv.ws.token}")
        assert st == 200

        st, html = c("GET", "/disintegration")
        assert st == 200 and b"What limits disintegration" in html
        assert b"Full Voxelized CT Tablet" in html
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

        st, pv = c("POST", "/api/asd/ct_preview", {"exemplar_id": "exemplar_scan_a", "structure": {"sim_voxel_um": 25.0}})
        assert st == 200 and pv["tablet_3d"]["n_voxels"] > 5000

        st, psd = c("POST", "/api/asd/parse_psd", {"text": "10, 20\n50, 50\n150, 30"})
        assert st == 200 and len(psd["bins"]) == 3 and psd["d10_um"] < psd["d50_um"] < psd["d90_um"]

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

        # Run a real tabpore CT segmentation via /api/asd/run_demo_ct and verify it drives /api/asd/simulate
        st, demo_ct = c("POST", "/api/asd/run_demo_ct", {})
        assert st == 200 and demo_ct["has_real_ct_volume"] is True
        st, schema2 = c("GET", "/api/asd/schema")
        assert st == 200 and any(r["id"] == demo_ct["id"] for r in schema2["ct_runs"])
        st, sim_real = c("POST", "/api/asd/simulate", {"run_id": demo_ct["id"]})
        assert st == 200 and sim_real["ct_origin"] == "tabpore_real_ct"

        # Attaching an existing tabpore results folder works identically
        res_folder = tmp_path / "ws" / "runs" / demo_ct["id"]
        st, attached = c("POST", "/api/asd/attach_ct_run", {"folder": str(res_folder)})
        assert st == 200 and attached["has_real_ct_volume"] is True

        # Export 3D simulation bundle (.zip: ParaView .pvd/.vti, ImageJ 4D TIFF, NumPy, CSV)
        st, zbytes = c("POST", "/api/asd/export_3d", {"payload": {"run_id": demo_ct["id"]}, "result": sim_real})
        assert st == 200 and isinstance(zbytes, (bytes, bytearray)) and len(zbytes) > 5000
        import io
        import xml.etree.ElementTree as ET
        import zipfile
        import tifffile

        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            names = set(zf.namelist())
            assert "paraview/simulation.pvd" in names
            assert "paraview/frame_00.vti" in names
            assert "paraview/frame_15.vti" in names
            assert "imagej/ca_states_4d_tzyx.tif" in names
            assert "imagej/ct_labels_zyx.tif" in names
            assert "numpy/ca_states_tzyx.npy" in names
            assert "tables/kinetics.csv" in names
            assert "README_EXPORT.txt" in names
            # Validate ParaView PVD & VTI XML structure
            pvd_root = ET.fromstring(zf.read("paraview/simulation.pvd"))
            assert len(pvd_root.findall(".//DataSet")) == 16
            vti_root = ET.fromstring(zf.read("paraview/frame_00.vti"))
            assert len(vti_root.findall(".//DataArray")) == 3
            # Validate ImageJ 4D TIFF decodes cleanly
            arr_4d = tifffile.imread(io.BytesIO(zf.read("imagej/ca_states_4d_tzyx.tif")))
            assert arr_4d.ndim == 4 and arr_4d.shape[0] == 16
    finally:
        srv.jobs.shutdown()
        srv.shutdown()
        srv.server_close()


def test_spherical_psd_accuracy_and_octant_homogeneity():
    """Verify multi-component 3D spherical PSD placement matches target volume fractions,
    tracks target D50 without d^3 skew, and achieves homogeneous 3D octant mixing."""
    from asd_disint.engine import preview_ct_tablet

    form5 = [
        {"id": "asd", "name": "HPMC ASD", "role": "asd_polymer", "weight_pct": 66.0, "true_density_g_cm3": 1.26, "d10_um": 20.0, "d50_um": 45.0, "d90_um": 95.0},
        {"id": "mcc", "name": "MCC PH-102", "role": "filler_insoluble", "weight_pct": 18.0, "true_density_g_cm3": 1.56, "d10_um": 35.0, "d50_um": 90.0, "d90_um": 180.0},
        {"id": "ccs", "name": "Croscarmellose Na", "role": "disintegrant", "weight_pct": 4.0, "true_density_g_cm3": 1.52, "d10_um": 15.0, "d50_um": 38.0, "d90_um": 80.0},
        {"id": "kcl", "name": "KCl", "role": "salt_kosmotropic", "weight_pct": 11.0, "true_density_g_cm3": 1.98, "d10_um": 25.0, "d50_um": 65.0, "d90_um": 140.0},
        {"id": "mgst", "name": "Mg Stearate", "role": "lubricant", "weight_pct": 1.0, "true_density_g_cm3": 1.09, "d10_um": 3.0, "d50_um": 8.0, "d90_um": 18.0},
    ]

    pv_rve = preview_ct_tablet({
        "formulation": form5,
        "sim_domain": "micro_rve",
        "grid_preset": "fine",
        "structure": {"sim_voxel_um": 10.0},
        "seed": 42,
    })
    ver = pv_rve["voxel_blend"]["verification"]
    assert ver["n_spheres_total"] > 200
    assert ver["max_vol_err_pct"] <= 1.5
    assert ver["homogeneity_index_pct"] >= 80.0
    # Check MCC (D50=90 µm) and KCl (D50=65 µm) realized spherical D50 track target closely
    by_id = {c["id"]: c for c in ver["per_component"]}
    assert 65.0 <= by_id["mcc"]["realized_d50_um"] <= 115.0
    assert 45.0 <= by_id["kcl"]["realized_d50_um"] <= 85.0
    assert by_id["ccs"]["n_spheres"] >= 15
    assert "mid_slice_2d" in pv_rve and pv_rve["mid_slice_2d"]["voxel_um"] == 10.0

    # Verify whole-tablet physical particle scale & HPC telemetry (RVE vs Full Tablet parcels)
    sc_rve = ver["scale_context"]
    assert sc_rve["representation_kind"] == "true_scale_spheres"
    assert sc_rve["whole_tablet_particles_total"] > 10_000_000
    assert sc_rve["whole_tablet_particles_resolved"] > 1_000_000
    assert sc_rve["full_tablet_voxels_at_dx"] > 100_000_000
    assert sc_rve["rve_inverse_ratio"] > 100.0
    assert sc_rve["scaled_whole_tablet_spheres"] > 1_000_000
    assert by_id["asd"]["whole_tablet_particles"] > 1_000_000

    pv_full = preview_ct_tablet({
        "formulation": form5,
        "sim_domain": "full_tablet",
        "grid_preset": "standard",
        "structure": {"sim_voxel_um": 25.0},
        "seed": 42,
    })
    sc_full = pv_full["voxel_blend"]["verification"]["scale_context"]
    assert sc_full["representation_kind"] == "coarse_grained_parcels"
    assert sc_full["grid_voxel_um"] > sc_full["sim_voxel_um"] * 1.35
    assert sc_full["whole_tablet_particles_total"] > 10_000_000


def test_submicron_05um_rve_and_grid_presets():
    """Verify 0.5 µm voxel resolution (cutoff 0.7 µm), True-Scale CT RVE simulation,
    and Standard < Fine < Ultra-Fine grid scaling."""
    from asd_disint.engine import preview_ct_tablet, simulate_disintegration
    from asd_disint.parameters import psd_volume_distribution

    psd = psd_volume_distribution({"d10_um": 1.5, "d50_um": 4.0, "d90_um": 9.0}, 0.5)
    assert abs(psd["cutoff_um"] - 0.7) < 1e-3
    assert psd["f_resolved"] > 0.95

    form_fine = [
        {"id": "asd", "name": "SDD ASD", "role": "asd_polymer", "weight_pct": 55.0, "true_density_g_cm3": 1.26, "d10_um": 1.5, "d50_um": 4.0, "d90_um": 9.0},
        {"id": "mcc", "name": "MCC fine", "role": "filler_insoluble", "weight_pct": 25.0, "true_density_g_cm3": 1.56, "d10_um": 2.5, "d50_um": 6.0, "d90_um": 12.0},
        {"id": "ccs", "name": "CCS fine", "role": "disintegrant", "weight_pct": 6.0, "true_density_g_cm3": 1.52, "d10_um": 1.8, "d50_um": 4.5, "d90_um": 9.5},
        {"id": "kcl", "name": "KCl milled", "role": "salt_kosmotropic", "weight_pct": 12.0, "true_density_g_cm3": 1.98, "d10_um": 2.0, "d50_um": 5.0, "d90_um": 10.5},
        {"id": "mgst", "name": "MgSt", "role": "lubricant", "weight_pct": 2.0, "true_density_g_cm3": 1.09, "d10_um": 1.0, "d50_um": 2.5, "d90_um": 5.5},
    ]

    sim = simulate_disintegration({
        "formulation": form_fine,
        "sim_domain": "micro_rve",
        "grid_preset": "standard",
        "structure": {"sim_voxel_um": 0.5},
        "seed": 42,
    })
    assert sim["sim_domain"] == "micro_rve"
    assert sim["ca_3d"]["spacing_xyz_um"] == [0.5, 0.5, 0.5]
    assert sim["predicted_time"]["median_s"] > 0
    ver = sim["voxel_blend"]["verification"]
    assert ver["max_vol_err_pct"] <= 1.5
    assert ver["n_spheres_total"] > 100
    assert ver["scale_context"]["representation_kind"] == "true_scale_spheres"
    assert ver["scale_context"]["full_tablet_voxels_at_dx"] > 1e12
    assert ver["scale_context"]["full_tablet_ram_gb"] > 10_000.0
    assert "1:1 PSD spheres" in sim["engine_notice"]
    by_id = {c["id"]: c for c in ver["per_component"]}
    assert 2.5 <= by_id["asd"]["realized_d50_um"] <= 5.5

    # Verify grid_preset monotonically refines voxel grid
    n_std = preview_ct_tablet({"formulation": form_fine, "sim_domain": "micro_rve", "grid_preset": "standard", "structure": {"sim_voxel_um": 0.5}})["tablet_3d"]["n_voxels"]
    n_fine = preview_ct_tablet({"formulation": form_fine, "sim_domain": "micro_rve", "grid_preset": "fine", "structure": {"sim_voxel_um": 0.5}})["tablet_3d"]["n_voxels"]
    n_ultra = preview_ct_tablet({"formulation": form_fine, "sim_domain": "micro_rve", "grid_preset": "ultrafine", "structure": {"sim_voxel_um": 0.5}})["tablet_3d"]["n_voxels"]
    assert n_std < n_fine < n_ultra


def test_qa_regressions_parcel_scaling_validation_and_calibration(tmp_path):
    """Regression checks for QA-reported issues:
    1. Full CT Tablet parcel count does not collapse at small Δx (0.5 µm vs 25 µm).
    2. Calibration reports saturated=True with a note when target exceeds gel-sealing plateau.
    3. API rejects unknown run_id (404), empty/zero-weight formulations (400), and D10 > D50 (400).
    """
    import http.cookiejar
    import json
    import threading
    import urllib.error
    import urllib.request

    from asd_disint.engine import calibrate_k_gel, preview_ct_tablet
    from tabpore.app.server import Workspace, make_server

    # 1. Full tablet parcel count should stay rich (not collapse to ~70 blobs) at Δx = 0.5 µm
    pv_25 = preview_ct_tablet({"exemplar_id": "exemplar_scan_a", "sim_domain": "full_tablet", "structure": {"sim_voxel_um": 25.0}})
    pv_05 = preview_ct_tablet({"exemplar_id": "exemplar_scan_a", "sim_domain": "full_tablet", "structure": {"sim_voxel_um": 0.5}})
    n_25 = pv_25["voxel_blend"]["verification"]["n_spheres_total"]
    n_05 = pv_05["voxel_blend"]["verification"]["n_spheres_total"]
    assert n_05 >= n_25 and n_05 > 500

    # 2. Calibration saturation flag on unreachable 60 min target for low-cohesion Scan A
    cal_sat = calibrate_k_gel({"exemplar_id": "exemplar_scan_a"}, 60.0)
    assert cal_sat["saturated"] is True
    assert "plateau" in cal_sat["note"].lower()

    # 3. API HTTP 404 / 400 validation
    srv = make_server(tmp_path / "ws_val", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        op.open(f"http://127.0.0.1:{port}/?key={srv.ws.token}").read()

        def post(path, body):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                r = op.open(req)
                return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        st, d = post("/api/asd/simulate", {"run_id": "nonexistent-run-id"})
        assert st == 404 and "not found" in d["error"].lower()

        st, d = post("/api/asd/ct_preview", {"formulation": []})
        assert st == 400 and "at least one" in d["error"].lower()

        st, d = post("/api/asd/simulate", {"formulation": [{"name": "ASD", "role": "asd_polymer", "weight_pct": 0}]})
        assert st == 400 and "greater than 0" in d["error"].lower()

        st, d = post("/api/asd/simulate", {
            "formulation": [{"name": "MCC", "role": "filler_insoluble", "weight_pct": 100, "d10_um": 150, "d50_um": 100, "d90_um": 190}]
        })
        assert st == 400 and "d10" in d["error"].lower()
    finally:
        srv.jobs.shutdown()
        srv.shutdown()
        srv.server_close()



