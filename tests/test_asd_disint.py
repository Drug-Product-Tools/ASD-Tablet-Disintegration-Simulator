"""Tests for asd_disint parameter registry, conversions, exemplar surrogate, and web UI routes."""

from __future__ import annotations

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
    analyze_psd,
    preview_evaluate,
    render_parameters_markdown,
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

        # Authenticate via tabpore key
        st, _ = c("GET", f"/?key={srv.ws.token}")
        assert st == 200

        st, html = c("GET", "/disintegration")
        assert st == 200 and b"What limits disintegration" in html
        assert c("GET", "/asd-static/disintegration.css")[0] == 200
        assert c("GET", "/asd-static/disintegration.js")[0] == 200
        # Path traversal blocked
        assert c("GET", "/asd-static/../__init__.py")[0] == 404

        st, schema = c("GET", "/api/asd/schema")
        assert st == 200
        assert len(schema["parameters"]) == len(PARAMETERS)
        assert len(schema["exemplars"]) == 2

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
