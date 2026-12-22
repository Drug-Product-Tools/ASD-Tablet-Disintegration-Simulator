import numpy as np
import pytest

import tabpore as tp
from conftest import ball, cylinder
from tabpore._utils import edt
from tabpore.porosity import (density_porosity, local_thickness, open_pore_mask, percolation_through_thickness,
                              pore_size_distribution, porosity_metrics, tablet_geometry)
from tabpore.segment import Segmentation


def _tablet(shape=(50, 80, 80), radius=34, half_height=16):
    return cylinder(shape, (shape[0] // 2, shape[1] // 2, shape[2] // 2), radius, half_height)


def test_open_and_closed_porosity_exact():
    env = _tablet()
    closed = ball(env.shape, (25, 40, 40), 5) & env
    opened = ball(env.shape, (9, 40, 60), 4) & env  # cut by the top face
    seg = Segmentation(env, closed | opened, ~env)
    m, open_mask = porosity_metrics(seg, voxel_size_um=10.0, depth=edt(env), shell_vox=0)
    n_env = env.sum()
    assert m["total_percent"] == pytest.approx(100 * (closed | opened).sum() / n_env)
    assert m["open_percent"] == pytest.approx(100 * opened.sum() / n_env)
    assert m["closed_percent"] == pytest.approx(100 * closed.sum() / n_env)
    assert m["n_closed_pores"] == 1
    assert np.array_equal(open_mask, opened)


def test_roi_mode_open_means_touching_volume_faces():
    pores = np.zeros((20, 20, 20), bool)
    pores[0:3, 5:8, 5:8] = True  # touches face
    pores[9:12, 9:12, 9:12] = True  # enclosed
    assert open_pore_mask(pores, None).sum() == 27


def test_local_thickness_of_ball_and_slab():
    b = ball((41, 41, 41), (20, 20, 20), 12)
    lt = local_thickness(b, sizes=40)
    assert np.median(lt[b]) == pytest.approx(12, abs=1.0)
    slab = np.zeros((30, 30, 30), bool)
    slab[:, :, 10:18] = True  # 8 voxels thick
    lt = local_thickness(slab, sizes=40)
    assert np.median(lt[slab]) == pytest.approx(4.0, abs=0.75)


def test_pore_size_distribution_two_sizes():
    shape = (60, 60, 120)
    pores = ball(shape, (30, 30, 30), 6) | ball(shape, (30, 30, 85), 14)
    table, s = pore_size_distribution(pores, voxel_size_um=2.0, sizes=40)
    assert table["cumulative_fraction"].iloc[-1] == pytest.approx(1.0)
    assert s["d50_um"] == pytest.approx(2 * 2 * 14, rel=0.15)  # large ball holds most of the volume
    assert s["d10_um"] < s["d50_um"]


@pytest.mark.parametrize("axis", [0, 2])
def test_geometry_finds_compression_axis_and_size(axis):
    shape = (90, 90, 90)
    env = cylinder(shape, (45, 45, 45), 40, 12, axis=axis)
    g = tablet_geometry(env)
    assert abs(g.axis[axis]) > 0.99
    assert g.thickness_vox == pytest.approx(25, abs=1.5)
    assert g.diameter_vox == pytest.approx(81, abs=2)


def test_geometry_rod_like_shape_uses_long_axis():
    env = cylinder((120, 60, 60), (60, 30, 30), 12, 50, axis=0)
    assert abs(tablet_geometry(env).axis[0]) > 0.99


def test_percolation_through_tablet():
    env = _tablet()
    depth = edt(env)
    vertical = cylinder(env.shape, (25, 40, 40), 3, 30) & env  # face to face along axis 0
    horizontal = cylinder(env.shape, (25, 40, 40), 3, 30, axis=2) & env  # side to side
    g = tablet_geometry(env)
    assert percolation_through_thickness(vertical, env, g, depth, shell_vox=2)["percolates"]
    assert not percolation_through_thickness(horizontal, env, g, depth, shell_vox=2)["percolates"]


def test_percolation_roi_mode():
    pores = np.zeros((30, 20, 20), bool)
    pores[:, 8:11, 8:11] = True
    g = tablet_geometry(np.ones(pores.shape, bool), compression_axis=0, full_mode=True)
    assert percolation_through_thickness(pores, np.ones(pores.shape, bool), g, None)["percolates"]
    pores[15] = False
    assert not percolation_through_thickness(pores, np.ones(pores.shape, bool), g, None)["percolates"]


def test_density_porosity():
    d = density_porosity(envelope_volume_mm3=250.0, mass_mg=300.0, true_density_g_cm3=1.5, ct_porosity_percent=12.0)
    assert d["solid_fraction"] == pytest.approx(0.8)
    assert d["total_porosity_percent"] == pytest.approx(20.0)
    assert d["sub_resolution_porosity_percent"] == pytest.approx(8.0)


def test_end_to_end_on_phantom_close_to_truth(small_phantom):
    ph = small_phantom
    res = tp.analyze(ph.volume, tp.Config(network=False, psd=False), voxel_size_um=ph.voxel_size_um)
    p = res.porosity
    depth = edt(ph.envelope)
    core = depth > res.config.shell_vox(ph.voxel_size_um)
    true_core = 100 * (ph.pores & core).sum() / core.sum()
    # pores of 1.5-4.5 voxels radius blurred by a sigma 0.8 voxel point-spread: a little is lost
    assert -2.5 < p["total_percent"] - ph.porosity_percent < 0.5
    assert -2.5 < p["core_percent"] - true_core < 0.5
    assert abs(p["envelope_voxels"] / ph.envelope.sum() - 1) < 0.02
    vals = [s["porosity_percent"] for s in res.sensitivity]
    assert min(vals) < ph.porosity_percent < max(vals) + 1.0
    assert res.preprocessing["filter"] in ("none", "gaussian", "median")
    assert {"axial", "radial", "depth"} <= set(res.profiles["profile"])
