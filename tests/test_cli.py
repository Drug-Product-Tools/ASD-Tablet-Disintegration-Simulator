import json

import numpy as np
import pandas as pd
import pytest

from tabpore.cli import main
from tabpore.config import DEFAULT_CONFIG_YAML, Config


def test_default_config_file_matches_defaults(tmp_path):
    assert main(["config", "-o", str(tmp_path / "c.yaml")]) == 0
    assert Config.from_yaml(tmp_path / "c.yaml") == Config()
    assert (tmp_path / "c.yaml").read_text() == DEFAULT_CONFIG_YAML


def test_unknown_setting_is_rejected(tmp_path):
    (tmp_path / "c.yaml").write_text("treshold_method: otsu\n")
    with pytest.raises(ValueError, match="Unknown setting"):
        Config.from_yaml(tmp_path / "c.yaml")


def test_demo_end_to_end(tmp_path):
    out = tmp_path / "demo"
    assert main(["demo", "--size", "tiny", "-o", str(out), "-q"]) == 0
    res = out / "results"
    summary = json.loads((res / "summary.json").read_text())
    assert 0 < summary["porosity"]["total_percent"] < 30
    assert summary["network"]["n_channels"] > 0
    assert summary["memory"]["mode"] == "in memory"
    for f in ("profiles.csv", "threshold_sensitivity.csv", "pore_size_distribution.csv", "report.md",
              "figures/qc_slices.png", "figures/qc_histogram.png", "figures/network_overview.png",
              "network/channels.csv", "network/nodes.csv", "network/channels.vtk", "network/ingress_uptake.csv"):
        assert (res / f).exists(), f
    ing = summary["network"]["ingress"]                            # the water model says what it is
    assert "not a prediction" in ing["interpretation"] and ing["inertial_time_s_median_open_channel"] > 0
    assert "The water model is an illustration, not a prediction" in (res / "report.md").read_text(encoding="utf-8")
    v = json.loads((out / "demo_validation.json").read_text())
    assert abs(v["estimate"]["total_percent"] - v["truth"]["total_percent"]) < 3.0


def test_run_requires_voxel_size_then_works(tmp_path, tiny_phantom, capsys):
    np.save(tmp_path / "scan.npy", tiny_phantom.volume)
    assert main(["run", str(tmp_path / "scan.npy"), "-o", str(tmp_path / "r"), "-q"]) == 1
    assert "voxel size" in capsys.readouterr().err.lower()
    assert main(["run", str(tmp_path / "scan.npy"), "-o", str(tmp_path / "r"), "--voxel-size", "10",
                 "--no-network", "--no-psd", "--export-masks", "-q"]) == 0
    assert (tmp_path / "r" / "masks" / "pores.tif").exists()


def test_batch_with_sample_table(tmp_path, tiny_phantom):
    for name in ("a", "b"):
        np.save(tmp_path / f"{name}.npy", tiny_phantom.volume)
    pd.DataFrame({"sample": ["a", "b"], "tablet_mass_mg": [0.30, 0.31],
                  "true_density_g_cm3": [1.5, 1.5]}).to_csv(tmp_path / "samples.csv", index=False)
    rc = main(["batch", str(tmp_path / "a.npy"), str(tmp_path / "b.npy"), "-o", str(tmp_path / "out"),
               "--voxel-size", "10", "--samples", str(tmp_path / "samples.csv"), "--no-network", "--no-psd", "-q"])
    assert rc == 0
    df = pd.read_csv(tmp_path / "out" / "batch_summary.csv")
    assert list(df["sample"]) == ["a", "b"]
    assert "density_porosity.total_porosity_percent" in df.columns
    # same filter for every sample in a study
    s = [json.loads((tmp_path / "out" / n / "summary.json").read_text())["preprocessing"]["filter"] for n in "ab"]
    assert s[0] == s[1]


def test_binning_doubles_the_analysis_voxel_size(tmp_path, tiny_phantom):
    """Regression: --voxel-size is the source size; after --bin 2 all geometry uses twice that."""
    np.save(tmp_path / "scan.npy", tiny_phantom.volume)
    out = {}
    for b in (1, 2):
        assert main(["run", str(tmp_path / "scan.npy"), "-o", str(tmp_path / f"r{b}"), "--voxel-size", "10",
                     "--bin", str(b), "--no-network", "--no-psd", "-q"]) == 0
        out[b] = json.loads((tmp_path / f"r{b}" / "summary.json").read_text())
    assert out[1]["voxel_size_um"] == 10 and out[2]["voxel_size_um"] == 20
    v1, v2 = (out[b]["tablet"]["envelope_volume_mm3"] for b in (1, 2))
    assert v2 == pytest.approx(v1, rel=0.1)  # same physical tablet, whatever the binning


def test_roi_mode_does_not_trust_noise_estimate(tiny_phantom):
    """Regression: with no air in the field the noise estimate is meaningless, so auto must not pick a median."""
    from tabpore.pipeline import preprocess
    cfg = Config.from_dict({"envelope_mode": "full", "denoise": "auto"}) if hasattr(Config, "from_dict") else Config(envelope_mode="full")
    vol = tiny_phantom.volume[10:50, 10:50, 10:50]
    _, info = preprocess(vol, cfg)
    assert info["filter"] == "gaussian" and info["sigma"] == 0.5


def test_auto_denoise_cutoffs():
    """Cut-offs from the phantom calibration and the literature check (README): none >= 8, Gaussian 2-8, median < 2."""
    from tabpore.pipeline import choose_filter
    assert choose_filter(12.0)[0] == "none"
    assert choose_filter(3.9)[0] == "gaussian" and choose_filter(3.2)[0] == "gaussian"
    assert choose_filter(1.7)[0] == "median"
    assert choose_filter(None)[0] == "median"
