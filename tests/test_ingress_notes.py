"""The statement of what the water model assumes and leaves out (tabpore.ingress_notes)."""
import json
import re
from pathlib import Path

import pandas as pd

from tabpore import ingress_notes as notes

ROOT = Path(__file__).resolve().parents[1]


def test_every_citation_resolves_and_every_reference_is_cited():
    d = notes.as_dict()
    assert set(notes.cited_keys()) == set(notes.REFERENCES)      # nothing cited is missing, nothing listed is uncited
    for r in d["references"]:
        assert r["doi"].startswith("10.") and r["url"] == "https://doi.org/" + r["doi"]
    for group in re.findall(r"\{cite:([a-z0-9_,]+)\}", json.dumps(d)):
        assert all(k in notes.REFERENCES for k in group.split(","))
    titles = [s["title"] for s in d["sections"]]
    assert titles[:2] == ["Pores the scan cannot see", "Mechanisms that depend on the materials"]


def test_markdown_and_plain_text_have_no_tokens():
    md = notes.as_markdown()
    assert md.startswith("## " + notes.TITLE)
    for s in notes.SECTIONS:
        assert "### " + s["title"] in md
    for r in notes.REFERENCES.values():
        assert r["doi"].replace("(", "%28").replace(")", "%29") in md
    assert "{cite:" not in md
    fields = notes.summary_fields()
    assert "{cite:" not in json.dumps(fields)
    assert fields["not_modelled"][0] == "pores below the scan resolution"
    assert "not a prediction" in fields["interpretation"]


def test_readme_section_is_generated_from_the_module():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    start = readme.index("<!-- ingress-notes:start")
    body = readme[readme.index("-->", start) + 4:readme.index("<!-- ingress-notes:end -->")]
    assert body == notes.as_markdown(level=2), "run python tools/regen_readme_notes.py to regenerate it"


def test_inertial_time_and_run_paragraph():
    assert abs(notes.inertial_time_s(20, 0.000692) - 7.18e-5) < 1e-7          # rho r^2 / (8 mu), water at 37 C
    up = pd.DataFrame({"time_s": [1e-6, 1e-5, 1e-4, 1e-3], "wetted_fraction": [0.1, 0.3, 0.6, 1.0]})
    assert notes.fraction_reached_by(up, 5e-5) == 0.3
    assert notes.fraction_reached_by(up, 1e-7) == 0.0
    stats = {"ingress": {"t50_s": 2e-4, "t90_s": 8e-4,
                         "fluid": {"surface_tension_n_m": 0.07, "viscosity_pa_s": 0.000692, "contact_angle_deg": 0.0}},
             "channel_radius_um_open_length_weighted": {"median": 20.0}}
    txt = notes.run_markdown(stats, up)
    assert "71.8 µs" in txt and "30 %" in txt and "not wetting or disintegration times" in txt
    assert notes.run_markdown({}) == ""
