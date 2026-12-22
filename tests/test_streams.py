"""Centreline (stream) network and the capillary ingress model."""

import numpy as np
import pytest

from tabpore._kernels import washburn_arrival
from tabpore._utils import edt
from tabpore.streams import WATER_37C, extract_streams, save_streams

VS = 10.0  # µm


def _labels(open_mask, closed_mask=None, margin=3):
    """0 outside, 1 solid inside a box ``margin`` voxels from the faces, 2/3 open/closed pores."""
    lab = np.zeros(open_mask.shape, np.uint8)
    lab[margin:-margin, margin:-margin, margin:-margin] = 1
    lab[open_mask] = 2
    if closed_mask is not None:
        lab[closed_mask] = 3
    return lab


def _segment(shape, p0, p1, r):
    zz, yy, xx = np.indices(shape)
    P = np.stack([zz, yy, xx], -1).astype(float)
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    d = p1 - p0
    t = np.clip(((P - p0) @ d) / (d @ d), 0, 1)
    return ((P - (p0 + t[..., None] * d)) ** 2).sum(-1) <= r * r


def _net(lab, **kw):
    return extract_streams(lab, VS, depth=edt(lab > 0), **kw)


def _chain(n):
    """CSR adjacency of a straight line of n voxels along x."""
    nbr, indptr = [], [0]
    for i in range(n):
        nbr += [j for j in (i - 1, i + 1) if 0 <= j < n]
        indptr.append(len(nbr))
    coords = np.stack([np.zeros(n), np.zeros(n), np.arange(n)], 1).astype(np.int32)
    return np.array(indptr, np.int64), np.array(nbr, np.int64), coords


def test_washburn_single_tube_is_exact():
    n, r = 200, 15e-6
    indptr, nbr, coords = _chain(n)
    src = np.zeros(n, bool)
    src[0] = True
    mu, gam = WATER_37C["viscosity_pa_s"], WATER_37C["surface_tension_n_m"]
    T, L, _, parent = washburn_arrival(indptr, nbr, coords, np.full(n, r), src, VS * 1e-6, mu, gam)
    x = np.arange(n) * VS * 1e-6
    assert np.allclose(T, 2 * mu * x ** 2 / (gam * r), rtol=1e-12)   # Lucas-Washburn: x^2 = gamma r t / (2 mu)
    assert np.allclose(L, x)
    assert parent[0] == -1 and parent[5] == 4
    # contact angle: times scale with 1 / cos(theta)
    T60, *_ = washburn_arrival(indptr, nbr, coords, np.full(n, r), src, VS * 1e-6, mu, gam * np.cos(np.pi / 3))
    assert np.allclose(T60[1:], 2 * T[1:], rtol=1e-12)


def test_washburn_two_tubes_in_series_match_the_flow_equation():
    """A narrow tube then a wide one: compare with direct integration of the meniscus motion,
    dx/dt = P_c / (pi r^2 R(x)), P_c = 2 gamma / r(x), R(x) = sum 8 mu dl / (pi r^4)."""
    n1, n2, r1, r2 = 300, 300, 8e-6, 20e-6
    n = n1 + n2
    indptr, nbr, coords = _chain(n)
    radius = np.where(np.arange(n) < n1, r1, r2)
    src = np.zeros(n, bool)
    src[0] = True
    mu, gam = WATER_37C["viscosity_pa_s"], WATER_37C["surface_tension_n_m"]
    T, *_ = washburn_arrival(indptr, nbr, coords, radius, src, VS * 1e-6, mu, gam)
    # reference: fine explicit integration over position (dt = dx * pi r^2 R / P_c)
    dx = VS * 1e-6 / 200
    xs = np.arange(0, (n - 1) * VS * 1e-6, dx) + dx / 2
    rr = np.where(xs < (n1 - 0.5) * VS * 1e-6, r1, r2)
    R = np.cumsum(8 * mu * dx / (np.pi * rr ** 4))
    t_ref = np.sum(dx * np.pi * rr ** 2 * R / (2 * gam / rr))
    assert T[-1] == pytest.approx(t_ref, rel=0.01)


def test_straight_tube_one_channel_open_at_both_ends():
    shape = (20, 20, 90)
    zz, yy, xx = np.indices(shape)
    tube = ((zz - 10) ** 2 + (yy - 10) ** 2 <= 16) & (xx >= 3) & (xx < 87)
    net = _net(_labels(tube))
    ch = net.channels
    assert len(ch) == 1 and bool(ch["open"].iloc[0])
    assert 84 * VS - 2 * 5 * VS <= ch["length_um"].iloc[0] <= 84 * VS
    assert ch["r_mean_um"].iloc[0] == pytest.approx(4 * VS, abs=0.6 * VS)  # radius within ~half a voxel
    assert ch["tortuosity"].iloc[0] == pytest.approx(1.0, abs=0.02)
    assert net.nodes["inlet"].sum() == 2                  # both ends open to the outside
    t = net.path_t_s
    mid = len(t) // 2
    assert t[0] == 0 and t[-1] == 0 and t[mid] == t.max()  # the fronts meet in the middle
    half = ch["length_um"].iloc[0] / 2 * 1e-6
    r = ch["r_mean_um"].iloc[0] * 1e-6
    t_an = 2 * WATER_37C["viscosity_pa_s"] * half ** 2 / (WATER_37C["surface_tension_n_m"] * r)
    assert t.max() == pytest.approx(t_an, rel=0.3)
    up = net.uptake["wetted_fraction"].to_numpy()
    assert np.all(np.diff(up) >= 0) and up[-1] == pytest.approx(1.0)


def test_y_junction_closed_pocket_and_ring():
    shape = (60, 70, 70)
    c = (30, 35, 35)
    y = _segment(shape, c, (30, 35, 3), 3.5) | _segment(shape, c, (30, 66, 50), 3.0) | _segment(shape, c, (30, 5, 60), 2.5)
    zz, yy, xx = np.indices(shape)
    ball = (zz - 12) ** 2 + (yy - 15) ** 2 + (xx - 15) ** 2 <= 16
    ring = (np.abs(np.hypot(yy - 50.0, xx - 15.0) - 8) <= 2) & (np.abs(zz - 48) <= 2)
    net = _net(_labels(y, ball | ring))
    ch, nd = net.channels, net.nodes
    junction = nd[nd["kind"] == "junction"]
    assert len(junction) == 1 and junction["degree"].iloc[0] == 3
    assert (ch["open"]).sum() == 3 and (ch["kind"] == "branch").sum() == 3
    loop = ch[ch["kind"] == "loop"]
    assert len(loop) == 1 and not loop["open"].iloc[0]
    assert loop["length_um"].iloc[0] == pytest.approx(2 * np.pi * 8 * VS, rel=0.15)
    pocket = nd[nd["kind"] == "isolated"]
    assert len(pocket) == 1 and not pocket["open"].iloc[0] and np.isinf(pocket["arrival_s"].iloc[0])
    assert np.isinf(ch.loc[~ch["open"], "arrival_first_s"]).all()
    assert np.isfinite(ch.loc[ch["open"], "arrival_last_s"]).all()
    assert net.stats["n_open_systems"] == 1 and net.stats["n_closed_systems"] == 2


def test_open_and_closed_pores_are_never_joined():
    """A closed pore touching an open channel only along an edge stays a separate system."""
    shape = (24, 24, 60)
    zz, yy, xx = np.indices(shape)
    tube = ((zz - 12) ** 2 + (yy - 8) ** 2 <= 4) & (xx >= 3) & (xx < 57)
    blob = (np.abs(zz - 12) <= 1) & (yy >= 11) & (yy <= 18) & (np.abs(xx - 30) <= 3)
    blob &= ~tube
    lab = _labels(tube, blob)
    net = _net(lab)
    assert set(net.channels["open"]) <= {True, False}
    closed_nodes = net.nodes[~net.nodes["open"]]
    assert len(closed_nodes) >= 1
    for _, c in net.channels.iterrows():
        assert net.nodes.loc[c["node1"], "open"] == c["open"] == net.nodes.loc[c["node2"], "open"]


def test_spurs_from_wall_bumps_are_pruned_but_surface_openings_kept():
    shape = (24, 24, 70)
    zz, yy, xx = np.indices(shape)
    tube = ((zz - 12) ** 2 + (yy - 12) ** 2 <= 25) & (xx >= 3) & (xx < 67)
    bump = tube | ((zz - 12) ** 2 + (yy - 17.5) ** 2 + (xx - 35) ** 2 <= 2.25)  # wall roughness, inside
    lab = _labels(bump)
    assert len(_net(lab, prune=0).channels) > 1
    assert len(_net(lab, prune=1.0).channels) == 1
    # a short side pocket that reaches the tablet surface is an opening for liquid: never pruned
    mouth = tube | ((zz - 12) ** 2 + (yy - 18) ** 2 + (xx - 35) ** 2 <= 4)
    net = _net(_labels(mouth), prune=1.0)
    assert len(net.channels) == 3
    assert net.nodes["inlet"].sum() == 3


def test_exports(tmp_path):
    shape = (60, 70, 70)
    c = (30, 35, 35)
    y = _segment(shape, c, (30, 35, 3), 3.5) | _segment(shape, c, (30, 66, 50), 3.0)
    net = _net(_labels(y))
    files = {f.name for f in save_streams(net, tmp_path, html=False)}
    assert {"channels.csv", "nodes.csv", "channel_paths.npz", "channels.vtk", "network_openpnm.npz",
            "ingress_uptake.csv", "network_summary.json"} <= files
    head = (tmp_path / "channels.vtk").read_bytes()
    n_pts = int(net.path_ptr[-1])
    assert f"POINTS {n_pts} float".encode() in head
    assert f"LINES {len(net.channels)} {len(net.channels) + n_pts}".encode() in head
    d = dict(np.load(tmp_path / "network_openpnm.npz"))
    assert d["throat.conns"].shape == (len(net.channels), 2)
    assert d["pore.coords"].max() < 1e-2  # metres
    paths = np.load(tmp_path / "channel_paths.npz")
    assert np.array_equal(paths["path_zyx"], net.path_zyx)


def test_no_pore_space_raises():
    with pytest.raises(ValueError):
        extract_streams(np.ones((10, 10, 10), np.uint8), VS)


def test_supplied_volume_accumulates_along_the_flow_tree():
    """One opening to the outside: the channel at the opening supplies all the open pore volume."""
    shape = (40, 60, 100)
    zz, yy, xx = np.indices(shape)
    trunk = ((zz - 20) ** 2 + (yy - 30) ** 2 <= 12) & (xx >= 3) & (xx <= 60)
    tree = trunk | _segment(shape, (20, 30, 60), (20, 44, 82), 2.5) | _segment(shape, (20, 30, 60), (20, 16, 82), 2.5)
    lab = _labels(tree)
    net = _net(lab)
    ch = net.channels
    total = float((lab == 2).sum()) * VS ** 3
    assert ch["volume_um3"].sum() + net.nodes["volume_um3"].sum() == pytest.approx(total)
    first = ch.loc[ch["inlet"]]
    assert len(first) == 1
    # everything but the pore volume held at the opening itself flows through this channel
    assert 0.95 * total <= first["supplies_um3"].iloc[0] <= total
    later = ch.loc[~ch["inlet"]]
    assert len(later) == 2 and (later["supplies_um3"] < 0.5 * total).all()
    assert (later["arrival_first_s"] > first["arrival_last_s"].iloc[0] * 0.99).all()
