"""Pore network as channels along the pore centrelines ("streams"), for modelling liquid ingress.

The pore space is thinned to its centrelines (3D medial-axis thinning, Lee, Kashyap & Chu
1994), and the centrelines are split into channels that run between junctions and dead ends.
Each channel keeps its whole path and the inscribed radius along it, so the network follows
the pores the way streams follow their beds, instead of reducing every pore region to a
sphere joined by straight throats. This is the medial-axis network of Lindquist et al.
(J. Geophys. Res. 101:8297, 1996).

Open and closed pores are thinned separately, so a channel never joins pore space that the
voxel analysis counts as open to pore space it counts as closed.

Water ingress (an illustration, not a prediction): liquid enters wherever an open channel
reaches the tablet surface. Each step along a centreline is treated as a cylinder of the local
inscribed radius, and the front advances by capillary (Lucas-Washburn) flow through the tubes
behind it (see :func:`tabpore._kernels.washburn_arrival`). Within the model, the order in which
channels fill depends only on the pore geometry and the liquid sets the time scale (times scale
with viscosity / (surface tension x cos contact angle)). The model runs on the resolved, rigid,
dry pores only; what it leaves out (unresolved pores, swelling, dissolution, cracking, air,
inertia) is set out, with the literature, in :mod:`tabpore.ingress_notes`.

Coordinates follow image conventions: x = column (axis 2), y = row (axis 1), z = slice
(axis 0), in µm.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from ._utils import jsonable, slab_ranges

log = logging.getLogger("tabpore")

OPEN, CLOSED = 2, 3  # label codes of open and closed pore voxels

# Liquid properties used when none are given: water at 37 °C.
WATER_37C = {"surface_tension_n_m": 0.0700, "viscosity_pa_s": 0.000692, "contact_angle_deg": 0.0}

_FORWARD = np.array([(dz, dy, dx) for dz in (0, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                     if (dz, dy, dx) > (0, 0, 0)], np.int64)


@dataclass
class StreamNetwork:
    """Centreline channel network of a pore space."""

    channels: pd.DataFrame     # one row per channel
    nodes: pd.DataFrame        # one row per junction, dead end or isolated pocket
    path_ptr: np.ndarray       # channel k's path is path_*[path_ptr[k]:path_ptr[k+1]]
    path_zyx: np.ndarray       # (n, 3) int32 voxel indices along the channels
    path_r_um: np.ndarray      # (n,) float32 inscribed radius along the channels
    path_t_s: np.ndarray       # (n,) float32 liquid arrival time (inf: never reached)
    uptake: pd.DataFrame | None
    stats: dict
    voxel_size_um: float
    shape: tuple
    fluid: dict = field(default_factory=dict)


def _read_fn(vol) -> Callable[[int, int], np.ndarray]:
    if isinstance(vol, np.ndarray):
        return lambda a, b: vol[a:b]
    return vol.read


def _gather(vol, lin: np.ndarray, shape) -> np.ndarray:
    if isinstance(vol, np.ndarray):
        return vol.reshape(-1)[lin]
    from .lowmem import gather_flat

    return gather_flat(vol.read, shape, lin)


def _skeleton_coords(read, shape, code: int, chunk: int):
    """Centreline voxels of the pore voxels labelled ``code`` (whole-volume thinning)."""
    from skimage.morphology import skeletonize

    Z = shape[0]
    mask = np.empty(shape, bool)
    for z0, z1 in slab_ranges(Z, chunk):
        mask[z0:z1] = read(z0, z1) == code
    if not mask.any():
        return np.zeros(0, np.int64)
    sk = skeletonize(mask, method="lee")
    del mask
    lin = np.flatnonzero(sk)
    del sk
    return lin.astype(np.int64)


def _adjacency(lin: np.ndarray, cls: np.ndarray, shape):
    """Symmetric 26-neighbour adjacency (CSR) of centreline voxels of the same class."""
    Z, Y, X = shape
    z, r = np.divmod(lin, Y * X)
    y, x = np.divmod(r, X)
    ii, jj = [], []
    n = lin.size
    for dz, dy, dx in _FORWARD:
        ok = (z + dz < Z) & (y + dy >= 0) & (y + dy < Y) & (x + dx >= 0) & (x + dx < X)
        src = np.flatnonzero(ok)
        tgt = lin[src] + (dz * Y + dy) * X + dx
        j = np.searchsorted(lin, tgt)
        j = np.minimum(j, n - 1)
        hit = (lin[j] == tgt) & (cls[src] == cls[j])
        ii.append(src[hit])
        jj.append(j[hit])
    i = np.concatenate(ii) if ii else np.zeros(0, np.int64)
    j = np.concatenate(jj) if jj else np.zeros(0, np.int64)
    rows = np.concatenate([i, j])
    cols = np.concatenate([j, i])
    order = np.argsort(rows, kind="stable")
    nbr = cols[order].astype(np.int64)
    deg = np.bincount(rows, minlength=n)
    indptr = np.zeros(n + 1, np.int64)
    np.cumsum(deg, out=indptr[1:])
    coords = np.stack([z, y, x], axis=1).astype(np.int32)
    return indptr, nbr, deg, coords, (i, j)


def _graph(lin, cls, shape):
    """Branches and node clusters of a centreline voxel set."""
    from ._kernels import trace_paths

    n = lin.size
    indptr, nbr, deg, coords, (i, j) = _adjacency(lin, cls, shape)
    is_node = deg != 2
    both = is_node[i] & is_node[j]
    g = coo_matrix((np.ones(int(both.sum()), np.int8), (i[both], j[both])), shape=(n, n))
    _, comp = connected_components(g, directed=False)
    node_vox = np.flatnonzero(is_node)
    uniq, inv = np.unique(comp[node_vox], return_inverse=True)
    cluster = np.full(n, -1, np.int64)
    cluster[node_vox] = inv
    nc = int(uniq.size)
    # every branch starts at a node voxel's neighbour, except loops (at least 3 path voxels each)
    cap_e = int(deg[is_node].sum()) + int((~is_node).sum()) // 3 + 1
    ea, eb, ptr, pv, loops = trace_paths(indptr, nbr, is_node, cluster, nc, cap_e)
    for k, s in enumerate(loops):  # closed loops without a junction get a node at their first voxel
        cluster[s] = nc + k
    return dict(indptr=indptr, nbr=nbr, deg=deg, coords=coords, is_node=is_node, cluster=cluster,
                n_clusters=nc + loops.size, ea=ea, eb=eb, ptr=ptr, pv=pv)


def _edge_lengths(coords, ptr, pv) -> np.ndarray:
    if pv.size < 2:
        return np.zeros(ptr.size - 1)
    c = coords[pv].astype(np.float64)
    step = np.sqrt(((c[1:] - c[:-1]) ** 2).sum(axis=1))
    cs = np.concatenate([[0.0], np.cumsum(step)])
    return cs[ptr[1:] - 1] - cs[ptr[:-1]]


def _cluster_radius(G, r_vox) -> np.ndarray:
    rc = np.zeros(G["n_clusters"])
    m = G["cluster"] >= 0
    np.maximum.at(rc, G["cluster"][m], r_vox[m])
    return rc


def _prune(G, r_vox, factor: float, protect: np.ndarray) -> np.ndarray:
    """Centreline voxels to drop: dead-end spurs no longer than ``factor`` x the radius of
    the junction they leave (bumps of the pore wall), and loops that close inside a node's
    ball. A spur that reaches a ``protect`` voxel (an opening to the outside) is kept.
    Returns a keep mask."""
    ea, eb, ptr, pv = G["ea"], G["eb"], G["ptr"], G["pv"]
    gdeg = np.bincount(np.concatenate([ea, eb]), minlength=G["n_clusters"])
    length = _edge_lengths(G["coords"], ptr, pv)
    rc = _cluster_radius(G, r_vox)
    keep = np.ones(r_vox.size, bool)
    cluster = G["cluster"]
    # small loops: drop the loop's own voxels, keep the node it hangs on
    loop = (ea == eb) & (length <= 2.0 * rc[ea])
    # spurs: dead end (graph degree 1) attached to a junction (degree >= 3)
    a_end = (gdeg[ea] == 1) & (gdeg[eb] >= 3)
    b_end = (gdeg[eb] == 1) & (gdeg[ea] >= 3)
    junction = np.where(a_end, eb, ea)
    spur = (a_end | b_end) & (length <= factor * rc[junction])
    if spur.any() and protect.any():
        eidx = np.repeat(np.arange(ea.size), np.diff(ptr))
        touches = np.zeros(ea.size, bool)
        np.logical_or.at(touches, eidx, protect[pv])
        end_cl = np.where(a_end, ea, eb)
        cl_prot = np.zeros(G["n_clusters"], bool)
        m = cluster >= 0
        np.logical_or.at(cl_prot, cluster[m], protect[m])
        spur &= ~touches & ~cl_prot[end_cl]
    for e in np.flatnonzero(loop | spur):
        path = pv[ptr[e]:ptr[e + 1]]
        if loop[e]:
            keep[path[1:-1]] = False
        else:
            keep[path[cluster[path] != junction[e]]] = False
    ends = np.where(a_end, ea, eb)[spur]
    if ends.size:
        keep[np.isin(cluster, ends)] = False  # the whole dead-end node, not just the voxel on the path
    log.debug("pruned %d spurs and %d small loops", int(spur.sum()), int(loop.sum()))
    return keep


def _inlets(cls, r_vox, depth_vox, comp) -> np.ndarray:
    """Open centreline voxels whose inscribed ball reaches the outside (within one voxel).
    An open system with no such voxel gets one inlet where it comes closest."""
    gap = depth_vox - r_vox
    src = (cls == OPEN) & (gap < 1.0)
    missing = np.setdiff1d(np.unique(comp[cls == OPEN]), np.unique(comp[src]))
    if missing.size:
        m = np.flatnonzero((cls == OPEN) & np.isin(comp, missing))
        o = m[np.lexsort((gap[m], comp[m]))]
        first = np.concatenate([[True], comp[o][1:] != comp[o][:-1]])
        src[o[first]] = True
    return src


def _uptake_curve(t: np.ndarray, vol: np.ndarray, n_points: int = 200) -> pd.DataFrame:
    fin = np.isfinite(t)
    total = vol.sum()
    if total <= 0 or not fin.any():
        return pd.DataFrame(columns=["time_s", "wetted_fraction"])
    order = np.argsort(t[fin], kind="stable")
    ts, cv = t[fin][order], np.cumsum(vol[fin][order]) / total
    pos = ts[ts > 0]
    t_lo = pos.min() if pos.size else 1e-9
    grid = np.unique(np.concatenate([np.geomspace(t_lo, ts.max(), n_points), [ts.max()]]))
    frac = cv[np.searchsorted(ts, grid, side="right") - 1]
    return pd.DataFrame({"time_s": grid, "wetted_fraction": frac})


def _time_at(curve: pd.DataFrame, q: float) -> float:
    if curve is None or not len(curve):
        return float("nan")
    k = np.searchsorted(curve["wetted_fraction"].to_numpy(), q)
    return float(curve["time_s"].iloc[min(k, len(curve) - 1)])


def _dist(x, w=None) -> dict:
    x = np.asarray(x, float)
    ok = np.isfinite(x)
    if w is not None:
        w = np.asarray(w, float)[ok]
    x = x[ok]
    if x.size == 0:
        return {}
    if w is None:
        w = np.ones_like(x)
    o = np.argsort(x)
    cw = np.cumsum(w[o]) / w.sum()
    q = lambda p: float(x[o][min(np.searchsorted(cw, p), x.size - 1)])
    return {"mean": float(np.average(x, weights=w)), "d10": q(0.1), "median": q(0.5), "d90": q(0.9),
            "max": float(x.max())}


def extract_streams(labels, voxel_size_um: float, depth=None, pore_dt=None, *, prune: float = 1.0,
                    ingress: bool = True, fluid: dict | None = None, chunk: int = 32,
                    volumes: bool = True, envelope_volume_mm3: float | None = None) -> StreamNetwork:
    """Channel network along the pore centrelines.

    labels : (z, y, x) uint8 volume (array, or slab-readable in low-memory mode) with
        0 = outside, 1 = solid, 2 = open pore, 3 = closed pore.
    depth : distance below the surface (voxels), e.g. the distance map of the envelope;
        None in ROI mode (then the volume faces are the outside).
    pore_dt : distance map of the pore space (voxels); computed if not given.
    prune : dead-end spurs no longer than ``prune`` x the radius of their junction are removed.
    ingress : estimate when liquid reaches each channel (capillary flow from the surface).
    fluid : surface_tension_n_m, viscosity_pa_s, contact_angle_deg (default: water at 37 °C).
    volumes : share the open pore volume out to the nearest centreline voxel (for the
        uptake curve and channel volumes); otherwise volumes are tube estimates.
    """
    shape = tuple(int(s) for s in labels.shape)
    Z, Y, X = shape
    vs = float(voxel_size_um)
    read = _read_fn(labels)
    fl = dict(WATER_37C)
    fl.update(fluid or {})

    lin_o = _skeleton_coords(read, shape, OPEN, chunk)
    lin_c = _skeleton_coords(read, shape, CLOSED, chunk)
    if lin_o.size + lin_c.size == 0:
        raise ValueError("No pore space to build a network from")
    lin = np.concatenate([lin_o, lin_c])
    cls = np.concatenate([np.full(lin_o.size, OPEN, np.uint8), np.full(lin_c.size, CLOSED, np.uint8)])
    order = np.argsort(lin)
    lin, cls = lin[order], cls[order]
    del lin_o, lin_c, order
    log.info("Centrelines: %d voxels (%d in open pores)", lin.size, int((cls == OPEN).sum()))

    # inscribed radius along the centrelines
    if pore_dt is None:
        r_vox = _pore_dt_at(read, shape, lin, chunk)
    else:
        r_vox = _gather(pore_dt, lin, shape).astype(np.float64)
    if depth is not None:
        depth_vox = _gather(depth, lin, shape).astype(np.float64)
    else:  # ROI: distance to the nearest volume face
        z, rem = np.divmod(lin, Y * X)
        y, x = np.divmod(rem, X)
        depth_vox = np.minimum.reduce([z, Z - 1 - z, y, Y - 1 - y, x, X - 1 - x]).astype(np.float64) + 1.0
    G = _graph(lin, cls, shape)
    if prune > 0:
        keep = _prune(G, r_vox, prune, (cls == OPEN) & (depth_vox - r_vox < 1.0))
        if not keep.all():
            G = None  # free the first graph before building the second
            lin, cls, r_vox, depth_vox = lin[keep], cls[keep], r_vox[keep], depth_vox[keep]
            G = _graph(lin, cls, shape)
        del keep
    n = lin.size
    coords = G["coords"]

    # skeleton components (separate channel systems)
    adj = coo_matrix((np.ones(G["nbr"].size, np.int8),
                      (np.repeat(np.arange(n), np.diff(G["indptr"])), G["nbr"])), shape=(n, n))
    n_sys, comp = connected_components(adj, directed=False)

    # capillary ingress
    T = np.full(n, np.inf)
    parent = np.full(n, -1, np.int64)
    src = _inlets(cls, r_vox, depth_vox, comp)
    if ingress and src.any():
        from ._kernels import washburn_arrival

        gcos = fl["surface_tension_n_m"] * np.cos(np.radians(fl["contact_angle_deg"]))
        if gcos <= 0:
            raise ValueError("contact angle must be below 90° for spontaneous capillary uptake")
        radius_m = np.maximum(r_vox, 0.5) * vs * 1e-6
        T, _, _, parent = washburn_arrival(G["indptr"], G["nbr"], coords, radius_m, src, vs * 1e-6,
                                           fl["viscosity_pa_s"], gcos)
        T[cls != OPEN] = np.inf
        del radius_m

    # pore volume per centreline voxel
    if volumes:
        vox_vol = _voronoi_volumes(read, shape, lin, cls, chunk)
    else:
        vox_vol = _tube_volumes(G, r_vox)
    vox_um3 = vs ** 3
    # pore volume that reaches each centreline voxel through it, along the arrival tree
    fed = np.zeros(n)
    if np.isfinite(T).any():
        from ._kernels import accumulate_downstream

        reach = np.flatnonzero(np.isfinite(T))
        order = reach[np.argsort(-T[reach], kind="stable")]
        fed = accumulate_downstream(order, parent, np.where(np.isfinite(T), vox_vol, 0.0))
        del order, reach
    del parent

    # ----- tables
    ea, eb, ptr, pv = G["ea"], G["eb"], G["ptr"], G["pv"]
    ne = ea.size
    nc = G["n_clusters"]
    cl = G["cluster"]
    length = _edge_lengths(coords, ptr, pv) * vs
    gdeg = np.bincount(np.concatenate([ea, eb]), minlength=nc) if ne else np.zeros(nc, np.int64)
    # nodes
    cm = cl >= 0
    cnt = np.bincount(cl[cm], minlength=nc).astype(float)
    pos = np.stack([np.bincount(cl[cm], weights=coords[cm, k], minlength=nc) for k in range(3)], axis=1)
    pos /= np.maximum(cnt, 1)[:, None]
    rn = _cluster_radius(G, r_vox)
    node_open = np.zeros(nc, bool)
    node_open[cl[cm]] = cls[cm] == OPEN
    node_inlet = np.zeros(nc, bool)
    np.logical_or.at(node_inlet, cl[cm], src[cm])
    tn = np.full(nc, np.inf)
    np.minimum.at(tn, cl[cm], T[cm])
    dn = np.full(nc, np.inf)
    np.minimum.at(dn, cl[cm], depth_vox[cm])
    vn = np.bincount(cl[cm], weights=vox_vol[cm], minlength=nc)
    kind = np.where(gdeg == 0, "isolated", np.where(gdeg == 1, "end", np.where(gdeg == 2, "pass", "junction")))
    nodes = pd.DataFrame({
        "node_id": np.arange(nc), "x_um": pos[:, 2] * vs, "y_um": pos[:, 1] * vs, "z_um": pos[:, 0] * vs,
        "radius_um": rn * vs, "degree": gdeg, "kind": kind, "open": node_open, "inlet": node_inlet,
        "depth_um": dn * vs, "volume_um3": vn * vox_um3, "arrival_s": tn})

    # channels
    eidx = np.repeat(np.arange(ne), np.diff(ptr))
    interior = np.ones(pv.size, bool)
    interior[ptr[:-1]] = False
    interior[ptr[1:] - 1] = False
    has_int = np.bincount(eidx[interior], minlength=ne) > 0
    use = interior | ~has_int[eidx]
    rp = r_vox[pv]
    r_min = np.full(ne, np.inf)
    np.minimum.at(r_min, eidx[use], rp[use])
    r_max = np.zeros(ne)
    np.maximum.at(r_max, eidx[use], rp[use])
    r_mean = np.bincount(eidx[use], weights=rp[use], minlength=ne) / np.maximum(np.bincount(eidx[use], minlength=ne), 1)
    vol_e = np.bincount(eidx[interior], weights=vox_vol[pv[interior]], minlength=ne)
    t_first = np.full(ne, np.inf)
    np.minimum.at(t_first, eidx, T[pv])
    t_last = np.full(ne, -np.inf)
    np.maximum.at(t_last, eidx, T[pv])
    inlet_e = np.zeros(ne, bool)
    np.logical_or.at(inlet_e, eidx, src[pv])
    fed_e = np.zeros(ne)
    np.maximum.at(fed_e, eidx, fed[pv])
    c0, c1 = coords[pv[ptr[:-1]]].astype(float), coords[pv[ptr[1:] - 1]].astype(float)
    straight = np.sqrt(((c1 - c0) ** 2).sum(axis=1)) * vs
    with np.errstate(divide="ignore", invalid="ignore"):
        tort = np.where((ea != eb) & (straight > 0), length / straight, np.nan)
    # link: between two junctions; branch: ends at a dead end or a surface opening (degree-1 node);
    # single: a channel on its own (both ends degree 1); loop: starts and ends at the same node
    ek = np.where(ea == eb, "loop", np.where((gdeg[ea] == 1) & (gdeg[eb] == 1), "single",
                                             np.where((gdeg[ea] == 1) | (gdeg[eb] == 1), "branch", "link")))
    channels = pd.DataFrame({
        "channel_id": np.arange(ne), "node1": ea, "node2": eb, "kind": ek, "open": cls[pv[ptr[:-1]]] == OPEN,
        "length_um": length, "straight_um": straight, "tortuosity": tort,
        "r_min_um": r_min * vs, "r_mean_um": r_mean * vs, "r_max_um": r_max * vs,
        "volume_um3": vol_e * vox_um3, "supplies_um3": fed_e * vox_um3, "inlet": inlet_e, "arrival_first_s": t_first,
        "arrival_last_s": np.where(np.isfinite(t_first), t_last, np.inf)})

    # pockets: closed pore systems whose centreline is a single node (no channel)
    uptake = None
    open_v = cls == OPEN
    if ingress and src.any():
        uptake = _uptake_curve(T[open_v], vox_vol[open_v])
    stats = _stats(channels, nodes, uptake, n_sys, comp, cls, src, vox_vol, vs, fl, envelope_volume_mm3,
                   ingress and bool(src.any()))
    log.info("Stream network: %d channels (%.1f mm, %.0f %% open), %d junctions, %d inlets%s",
             ne, length.sum() / 1000, stats.get("open_length_percent", 0), stats["n_junctions"], int(src.sum()),
             f"; half the open pore volume wet after {stats['ingress']['t50_s']:.3g} s" if stats.get("ingress") else "")
    path_t = T[pv].astype(np.float32)
    return StreamNetwork(channels, nodes, ptr.astype(np.int64), coords[pv], (r_vox[pv] * vs).astype(np.float32),
                         path_t, uptake, stats, vs, shape, fl)


def _pore_dt_at(read, shape, lin, chunk) -> np.ndarray:
    """Pore distance map at the given voxels, computed slab by slab."""
    from .lowmem import windowed_edt

    Z, Y, X = shape
    plane = Y * X
    out = np.zeros(lin.size)
    zz = lin // plane

    def sink(z0, z1, d):
        a, b = np.searchsorted(zz, [z0, z1])
        out[a:b] = d.reshape(-1)[lin[a:b] - z0 * plane]

    windowed_edt(lambda a, b: read(a, b) >= OPEN, Z, chunk, 16, sink)
    return out


def _tube_volumes(G, r_vox) -> np.ndarray:
    """Cylinder volume per centreline voxel: pi r^2 x half the length of its steps."""
    n = r_vox.size
    i = np.repeat(np.arange(n), np.diff(G["indptr"]))
    j = G["nbr"]
    c = G["coords"].astype(float)
    step = np.sqrt(((c[i] - c[j]) ** 2).sum(axis=1))
    half = np.bincount(i, weights=0.5 * step, minlength=n)
    half[half == 0] = 1.0
    return np.pi * r_vox ** 2 * half


def _voronoi_volumes(read, shape, lin, cls, chunk) -> np.ndarray:
    """Number of pore voxels nearest to each centreline voxel of the same class."""
    from scipy.spatial import cKDTree

    Z, Y, X = shape
    plane = Y * X
    out = np.zeros(lin.size)
    for code in (OPEN, CLOSED):
        idx = np.flatnonzero(cls == code)
        if not idx.size:
            continue
        zz, r = np.divmod(lin[idx], plane)
        yy, xx = np.divmod(r, X)
        tree = cKDTree(np.stack([zz, yy, xx], axis=1).astype(np.float32))
        acc = np.zeros(idx.size, np.int64)
        for z0, z1 in slab_ranges(Z, chunk):
            m = read(z0, z1) == code
            pz, py, px = np.nonzero(m)
            del m
            if not pz.size:
                continue
            q = np.stack([pz + z0, py, px], axis=1).astype(np.float32)
            del pz, py, px
            for s in range(0, q.shape[0], 2_000_000):
                _, k = tree.query(q[s:s + 2_000_000], workers=-1)
                acc += np.bincount(k, minlength=idx.size)
        out[idx] = acc
    return out


def _stats(ch, nodes, uptake, n_sys, comp, cls, src, vox_vol, vs, fl, env_mm3, did_ingress) -> dict:
    L = ch["length_um"].to_numpy()
    op = ch["open"].to_numpy()
    total = float(L.sum())
    junc = nodes["kind"] == "junction"
    st = {
        "method": "centrelines (medial-axis thinning, Lee et al. 1994)",
        "n_channels": int(len(ch)), "n_nodes": int(len(nodes)), "n_junctions": int(junc.sum()),
        "n_ends": int((nodes["kind"] == "end").sum()),
        "n_surface_openings": int(((nodes["kind"] == "end") & nodes["inlet"]).sum()),
        "n_isolated_pockets": int(((nodes["kind"] == "isolated")).sum()),
        "total_length_mm": total / 1000, "open_length_mm": float(L[op].sum()) / 1000,
        "open_length_percent": 100 * float(L[op].sum()) / total if total else 0.0,
        "mean_junction_degree": float(nodes.loc[junc, "degree"].mean()) if junc.any() else 0.0,
        "n_channel_systems": int(n_sys),
        "n_open_systems": int(np.unique(comp[cls == OPEN]).size),
        "n_closed_systems": int(np.unique(comp[cls == CLOSED]).size),
        "n_inlet_voxels": int(src.sum()),
        "channel_radius_um_length_weighted": _dist(ch["r_mean_um"], L),
        "channel_radius_um_open_length_weighted": _dist(ch.loc[op, "r_mean_um"], L[op]),
        "bottleneck_radius_um_open": _dist(ch.loc[op, "r_min_um"], L[op]),
        "tortuosity_link_channels": _dist(ch.loc[ch["kind"] == "link", "tortuosity"]),
        "voxel_size_um": vs,
    }
    if env_mm3:
        st["length_density_mm_per_mm3"] = total / 1000 / env_mm3
    if did_ingress:
        from .ingress_notes import WATER_DENSITY_KG_M3, inertial_time_s, summary_fields

        st["ingress"] = {
            "model": "illustrative capillary (Lucas-Washburn) flow along centrelines from surface inlets, through "
                     "the resolved pores only, rigid and dry; fastest single path, no flow sharing between branches",
            "fluid": dict(fl),
            "t10_s": _time_at(uptake, 0.10), "t50_s": _time_at(uptake, 0.50), "t90_s": _time_at(uptake, 0.90),
            "reached_fraction_of_open_volume": float(uptake["wetted_fraction"].iloc[-1]) if len(uptake) else 0.0,
            "uptake_exponent_10_50": _exponent(uptake, 0.10, 0.50),
        }
        r_med = st["channel_radius_um_open_length_weighted"].get("median")
        if r_med is not None and np.isfinite(r_med) and r_med > 0:
            # before about rho r^2 / (8 mu) the liquid's inertia, which the model leaves out, limits the flow
            st["ingress"]["inertial_time_s_median_open_channel"] = inertial_time_s(r_med, fl["viscosity_pa_s"])
            st["ingress"]["density_kg_m3_assumed"] = WATER_DENSITY_KG_M3
        st["ingress"].update(summary_fields())
    return st


def _exponent(curve, a, b) -> float:
    """Slope of log(wetted fraction) against log(time) between fractions a and b."""
    if curve is None or len(curve) < 3:
        return float("nan")
    f = curve["wetted_fraction"].to_numpy()
    t = curve["time_s"].to_numpy()
    m = (f >= a) & (f <= b) & (t > 0)
    if m.sum() < 3:
        return float("nan")
    return float(np.polyfit(np.log(t[m]), np.log(f[m]), 1)[0])


# ----------------------------------------------------------------------------- export

def write_vtk_polylines(path: str | Path, net: StreamNetwork, max_points: int | None = None) -> Path:
    """Legacy binary VTK polydata: one polyline per channel with radius, arrival time and
    open/closed per point. In ParaView, apply Tube with 'Vary Radius' = 'By Absolute Scalar'
    on radius_um to draw the channels at their width."""
    path = Path(path)
    vs = net.voxel_size_um
    ptr = net.path_ptr
    xyz = net.path_zyx[:, ::-1].astype(np.float32) * np.float32(vs)
    n = xyz.shape[0]
    ne = ptr.size - 1
    open_pt = np.repeat(net.channels["open"].to_numpy().astype(np.int32), np.diff(ptr))
    t = np.where(np.isfinite(net.path_t_s), net.path_t_s, -1).astype(np.float32)
    lines = np.empty(ne + n, np.int32)
    lens = np.diff(ptr)
    starts = ptr[:-1] + np.arange(ne)
    lines[starts] = lens
    body = np.ones(ne + n, bool)
    body[starts] = False
    lines[body] = np.arange(n, dtype=np.int32)
    with open(path, "wb") as fh:
        fh.write(b"# vtk DataFile Version 3.0\ntabpore stream network (um)\nBINARY\nDATASET POLYDATA\n")
        fh.write(f"POINTS {n} float\n".encode())
        fh.write(xyz.astype(">f4").tobytes())
        fh.write(f"\nLINES {ne} {ne + n}\n".encode())
        fh.write(lines.astype(">i4").tobytes())
        fh.write(f"\nCELL_DATA {ne}\nSCALARS channel_id int 1\nLOOKUP_TABLE default\n".encode())
        fh.write(np.arange(ne, dtype=">i4").tobytes())
        fh.write(f"\nPOINT_DATA {n}\nSCALARS radius_um float 1\nLOOKUP_TABLE default\n".encode())
        fh.write(net.path_r_um.astype(">f4").tobytes())
        fh.write(b"\nSCALARS arrival_s float 1\nLOOKUP_TABLE default\n")
        fh.write(t.astype(">f4").tobytes())
        fh.write(b"\nSCALARS open int 1\nLOOKUP_TABLE default\n")
        fh.write(open_pt.astype(">i4").tobytes())
        fh.write(b"\n")
    return path


def openpnm_dict(net: StreamNetwork) -> dict:
    """Nodes as pores and channels as throats, in SI units (OpenPNM ``network`` dictionary)."""
    um = 1e-6
    N, C = net.nodes, net.channels
    return {
        "pore.coords": N[["x_um", "y_um", "z_um"]].to_numpy() * um,
        "pore.diameter": 2 * N["radius_um"].to_numpy() * um,
        "pore.open": N["open"].to_numpy(),
        "pore.inlet": N["inlet"].to_numpy(),
        "throat.conns": C[["node1", "node2"]].to_numpy().astype(np.int64),
        "throat.length": C["length_um"].to_numpy() * um,
        "throat.diameter": 2 * C["r_min_um"].to_numpy() * um,
        "throat.mean_diameter": 2 * C["r_mean_um"].to_numpy() * um,
        "throat.volume": C["volume_um3"].to_numpy() * um ** 3,
        "throat.open": C["open"].to_numpy(),
    }


def save_streams(net: StreamNetwork, out_dir: str | Path, html: bool = True, plotlyjs: str = "inline",
                 title: str = "Pore channel network") -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    net.channels.to_csv(out / "channels.csv", index=False)
    net.nodes.to_csv(out / "nodes.csv", index=False)
    files += [out / "channels.csv", out / "nodes.csv"]
    np.savez_compressed(out / "channel_paths.npz", path_ptr=net.path_ptr, path_zyx=net.path_zyx,
                        path_r_um=net.path_r_um, path_t_s=net.path_t_s, voxel_size_um=net.voxel_size_um,
                        shape=np.array(net.shape))
    files.append(out / "channel_paths.npz")
    files.append(write_vtk_polylines(out / "channels.vtk", net))
    np.savez(out / "network_openpnm.npz", **openpnm_dict(net))
    files.append(out / "network_openpnm.npz")
    if net.uptake is not None:
        net.uptake.to_csv(out / "ingress_uptake.csv", index=False)
        files.append(out / "ingress_uptake.csv")
    (out / "network_summary.json").write_text(json.dumps(jsonable(net.stats), indent=2, ensure_ascii=False))
    files.append(out / "network_summary.json")
    if html:
        try:
            from .visualize import streams_html

            files.append(streams_html(net, out / "network_3d.html", plotlyjs=plotlyjs, title=title))
        except ImportError:
            log.warning("plotly is not installed: no interactive network view (pip install plotly)")
    return files
