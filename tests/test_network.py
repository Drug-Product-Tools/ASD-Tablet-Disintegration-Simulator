import numpy as np
import pytest

from tabpore.network import extract_network, save_network


def test_dumbbell_gives_two_connected_pores_and_one_isolated(dumbbell):
    net = extract_network(dumbbell, voxel_size_um=2.0)
    P, T = net.pores, net.throats
    assert len(P) == 3 and len(T) == 1
    assert sorted(P["coordination"]) == [0, 1, 1]
    assert T["inscribed_diameter_um"].iloc[0] == pytest.approx(2 * 3 * 2.0, rel=0.25)
    big = P.loc[P["coordination"] == 1, "inscribed_diameter_um"]
    assert np.allclose(big, 2 * 8 * 2.0, rtol=0.1)
    assert net.stats["n_clusters"] == 2
    assert net.stats["isolated_pore_fraction"] == pytest.approx(1 / 3)
    # SI dictionary for OpenPNM: coordinates in metres
    assert net.network_si["pore.coords"].max() < 1e-3


def test_surface_pores_flagged_from_exterior(dumbbell):
    exterior = np.zeros_like(dumbbell)
    exterior[:, :, 88:] = True  # air touching the isolated ball's side (x up to 83)
    exterior[:, :, 84:88] = False
    im = dumbbell.copy()
    im[18:23, 18:23, 83:88] = True  # little channel from the isolated ball to the air
    net = extract_network(im, voxel_size_um=1.0, exterior=exterior)
    flagged = net.pores.loc[net.pores["surface_pore"], "x_um"]
    assert len(flagged) == 1 and flagged.iloc[0] > 70


def test_exports(dumbbell, tmp_path):
    net = extract_network(dumbbell, voxel_size_um=2.0)
    files = save_network(net, tmp_path, html=True)
    names = {f.name for f in files}
    assert {"pores.csv", "throats.csv", "network_summary.json", "network.vtk", "network_openpnm.npz"} <= names
    vtk = (tmp_path / "network.vtk").read_text().splitlines()
    assert "POINTS 3 float" in vtk and "LINES 1 3" in vtk
    npz = dict(np.load(tmp_path / "network_openpnm.npz"))
    assert npz["throat.conns"].shape == (1, 2)
    pytest.importorskip("plotly")
    html = (tmp_path / "network_3d.html").read_text()
    assert "Plotly" in html and "coordination" in html


def test_empty_pore_space_raises():
    with pytest.raises(ValueError):
        extract_network(np.zeros((10, 10, 10), bool), voxel_size_um=1.0)


@pytest.mark.parametrize("parallel", [False, True])
def test_odd_sized_volume_and_faces_keep_all_pore_voxels(parallel):
    """PoreSpy's chunked SNOW trims odd sizes; tabpore pads so no pore voxel is lost."""
    shape = (41, 43, 95)
    zz, yy, xx = np.ogrid[: shape[0], : shape[1], : shape[2]]
    im = (zz - 20) ** 2 + (yy - 20) ** 2 + (xx - 22) ** 2 <= 64
    im[:, :, -3:] = True  # pore space on the last x faces
    net = extract_network(im, voxel_size_um=1.0, keep_regions=True, parallel=parallel)
    assert net.regions.shape == shape
    assert not (im & (net.regions == 0)).any()
    # coordinates are in the frame of the whole volume
    assert net.pores["x_um"].max() > 90
    assert net.pores.loc[net.pores["surface_pore"], "x_um"].min() > 90
