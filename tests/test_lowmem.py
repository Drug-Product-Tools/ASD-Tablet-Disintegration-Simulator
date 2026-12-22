"""Low-memory (slab) mode: every building block and the whole analysis must equal the in-memory result."""

import json

import numpy as np
import pytest
from scipy import ndimage as ndi

import tabpore as tp
from tabpore._utils import binary_closing_ball, border_labels, edt, structure
from tabpore.cli import main
from tabpore.lowmem import (DiskArray, Plan, Work, closing_ball_slabs, depth_map, label_slabs,
                            local_thickness_slabs, relabel)
from tabpore.porosity import _local_thickness_reference, local_thickness


def _blobs(shape, seed, sigma=2.5, level=0.5):
    rng = np.random.default_rng(seed)
    return ndi.gaussian_filter(rng.random(shape), sigma) > level


def test_disk_array_roundtrip(tmp_path):
    rng = np.random.default_rng(0)
    a = rng.random((9, 7, 5)).astype(np.float32)
    d = DiskArray(tmp_path / "a.npy", a.shape, a.dtype, create=True)
    d.write(0, a[:4])
    d.write(4, a[4:])
    assert np.array_equal(d.read(0, 9), a)
    assert np.array_equal(d.read_rows(2, 5), a[:, 2:5])
    d.write_rows(1, a[:, 1:3] * 2)
    b = a.copy()
    b[:, 1:3] *= 2
    assert np.array_equal(d.read(0, 9), b)
    idx = rng.integers(0, a.size, 50)
    assert np.array_equal(d.gather(idx, chunk=2), b.reshape(-1)[idx])
    d.flush()
    assert np.array_equal(np.load(tmp_path / "a.npy"), b)  # a plain .npy file


@pytest.mark.parametrize("conn", [6, 18, 26])
def test_slab_labelling_matches_whole_volume(conn):
    m = np.random.default_rng(conn).random((37, 23, 29)) < 0.33
    lab, n = ndi.label(m, structure=structure(conn))
    sl = label_slabs(lambda a, b: m[a:b], m.shape[0], 5, conn, faces=True)
    assert sl.n_comp == n
    assert np.array_equal(np.sort(sl.sizes), np.sort(np.bincount(lab.ravel())[1:]))
    g = np.concatenate([relabel(lambda a, b: m[a:b], sl, k) for k in range(len(sl.slabs))])
    pairs = np.unique(np.stack([lab[m], g[m]]), axis=1)
    assert pairs.shape[1] == n  # same partition into components
    on_face = border_labels(lab, n)
    assert np.array_equal(np.sort(on_face[pairs[0]]), np.sort(sl.face[pairs[1]]))


def test_depth_and_closing_equal_whole_volume(tmp_path):
    m = _blobs((31, 26, 40), 1, 3.0, 0.5)
    assert 0.2 < m.mean() < 0.8
    w = Work(tmp_path / "w")
    env = w.array("env", m.shape, np.uint8)
    env.write(0, m)
    out = w.array("depth", m.shape, np.float32)
    dmax = depth_map(env, out, w, budget_bytes=2e4)  # a few rows per pass
    ref = edt(m)
    assert np.array_equal(out.read(0, m.shape[0]), ref)
    assert dmax == pytest.approx(float(ref.max()))
    closed = w.array("closed", m.shape, np.uint8)
    closing_ball_slabs(env, closed, 3.5, chunk=4)
    assert np.array_equal(closed.read(0, m.shape[0]).view(bool), binary_closing_ball(m, 3.5))
    w.close()
    assert not (tmp_path / "w").exists()


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_local_thickness_painting_equals_definition(seed):
    m = _blobs((30, 34, 36), seed, 2 + seed, 0.52)
    ref = _local_thickness_reference(m, 25)
    assert np.array_equal(local_thickness(m, 25), ref)
    vals, cnt = np.unique(ref[m], return_counts=True)
    counts, _ = local_thickness_slabs(lambda a, b: m[a:b], m.shape[0], 25, Plan(m.shape, 3e5))
    assert counts == {float(v): int(c) for v, c in zip(vals.tolist(), cnt.tolist())}


def _labels(res):
    if res.labels is not None:
        return res.labels.read(0, res.labels.shape[0])
    return tp.pipeline.label_volume(res.segmentation.envelope, res.segmentation.pores, res.open_mask)


@pytest.mark.parametrize("mode", ["auto", "full"])
def test_low_memory_analysis_equals_in_memory(tmp_path, small_phantom, mode):
    vol = small_phantom.volume
    base = dict(figures=False, html=False, envelope_mode=mode)
    a = tp.analyze(vol, tp.Config(low_memory=False, **base), voxel_size_um=5.0)
    b = tp.analyze(vol, tp.Config(low_memory=True, memory_limit_gb=0.003, workdir=str(tmp_path / "w"), **base),
                   voxel_size_um=5.0)
    assert b.labels is not None and a.labels is None
    assert np.array_equal(_labels(a), _labels(b))
    assert a.threshold.value == b.threshold.value
    for key, va in a.porosity.items():
        vb = b.porosity[key]
        if isinstance(va, dict):
            assert va == pytest.approx(vb, rel=1e-9)
        else:
            assert va == pytest.approx(vb, rel=1e-12, nan_ok=True)
    assert a.percolation == b.percolation
    assert a.sensitivity == b.sensitivity
    assert a.profiles.equals(b.profiles)
    assert a.psd.equals(b.psd)
    assert a.psd_summary == pytest.approx(b.psd_summary, rel=1e-12)
    assert np.array_equal(a.geometry.axis, b.geometry.axis)
    assert a.network.channels.equals(b.network.channels)
    assert a.network.nodes.equals(b.network.nodes)
    b.work.close()


def test_low_memory_run_writes_outputs(tmp_path, tiny_phantom):
    np.save(tmp_path / "scan.npy", tiny_phantom.volume)
    out = tmp_path / "r"
    assert main(["run", str(tmp_path / "scan.npy"), "-o", str(out), "--voxel-size", "10", "--low-memory", "on",
                 "--memory-limit", "0.01", "--export-masks", "-q"]) == 0
    s = json.loads((out / "summary.json").read_text())
    assert s["memory"]["mode"].startswith("low-memory")
    from tabpore.lowmem import rss_anon_gb

    if rss_anon_gb() is not None:  # no reading on some platforms without psutil
        assert s["memory"]["peak_gb"] > 0
    for f in ("figures/qc_slices.png", "masks/pores.tif", "network/channels.csv", "report.md"):
        assert (out / f).exists(), f
    assert not (out / "_work").exists()  # the work folder is removed unless kept
    import tifffile

    pores = tifffile.imread(out / "masks" / "pores.tif") > 0
    assert pores.sum() == s["porosity"]["pore_voxels"]


def test_auto_switch_uses_installed_memory(monkeypatch):
    from tabpore import pipeline

    monkeypatch.setattr(pipeline, "_physical_memory_gb", lambda: 8.0)
    cfg = tp.Config()
    assert not pipeline.use_low_memory(cfg, (100, 100, 100))
    assert pipeline.use_low_memory(cfg, (1000, 1000, 1000))  # ~33 GB in memory
    assert not pipeline.use_low_memory(tp.Config(low_memory=False), (1000, 1000, 1000))
    assert tp.Config(low_memory="on").low_memory is True


def test_low_memory_run_without_filter_draws_qc_from_the_scan(tmp_path, tiny_phantom):
    """With no noise filter the QC planes are read from the scan file, which must still be open."""
    import tifffile

    tifffile.imwrite(tmp_path / "scan.tif", tiny_phantom.volume)
    out = tmp_path / "r"
    assert main(["run", str(tmp_path / "scan.tif"), "-o", str(out), "--voxel-size", "10", "--low-memory", "on",
                 "--denoise", "none", "--no-network", "--no-psd", "-q"]) == 0
    assert (out / "figures" / "qc_slices.png").exists()
