"""3D pore network extraction (SNOW algorithm via PoreSpy) and export.

The pore space is split into pore bodies with a marker-based watershed of the
distance transform (SNOW: Gostick, Phys. Rev. E 96, 023307, 2017). Each pore
body becomes a node; each shared face between two pore bodies becomes a throat.

Coordinates in the tables follow image conventions: x = column (axis 2),
y = row (axis 1), z = slice (axis 0), in µm.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ._utils import dilate6, faces, jsonable
from .porosity import TabletGeometry

log = logging.getLogger("tabpore")

_UM = 1e6


@dataclass
class PoreNetwork:
    pores: pd.DataFrame          # one row per pore body
    throats: pd.DataFrame        # one row per throat (pore1, pore2 are pore_id)
    stats: dict
    network_si: dict             # PoreSpy/OpenPNM dictionary in SI units (m, m², m³)
    regions: np.ndarray | None = None   # pore-body label image (label = pore_id + 1)


def _dist(x) -> dict:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return {}
    return {"mean": float(x.mean()), "d10": float(np.percentile(x, 10)), "median": float(np.median(x)),
            "d90": float(np.percentile(x, 90)), "max": float(x.max())}


def _serial_kwargs(ps, parallel: bool) -> dict:
    """Keyword that switches PoreSpy's SNOW between serial and chunked-parallel mode
    (``parallel_kw`` in PoreSpy 3, ``parallelization`` in PoreSpy 2)."""
    import inspect

    params = inspect.signature(ps.networks.snow2).parameters
    if "parallel_kw" in params:
        return {} if parallel else {"parallel_kw": {"divs": 1}}
    if "parallelization" in params:
        return {"parallelization": {} if parallel else None}
    return {}


def extract_network(
    pores: np.ndarray,
    voxel_size_um: float,
    exterior: np.ndarray | None = None,
    geom: TabletGeometry | None = None,
    sigma: float = 0.4,
    r_max: int = 4,
    envelope_volume_mm3: float | None = None,
    keep_regions: bool = False,
    parallel: bool = False,
) -> PoreNetwork:
    """Extract a pore network from a boolean pore mask.

    Parameters
    ----------
    pores : pore space (True) inside the tablet; the exterior must be False
    voxel_size_um : voxel edge length
    exterior : air around the tablet; pores touching it are flagged ``surface_pore``.
        In ROI mode (None) pores touching the volume faces are flagged instead.
    geom : tablet geometry, used for each pore's axial and radial position
    sigma, r_max : SNOW parameters (Gaussian smoothing of the distance map and
        radius of the peak-search window, in voxels)
    parallel : use PoreSpy's chunked, multi-core SNOW (faster on many cores; results can
        differ slightly at chunk borders). Default: serial, exact and reproducible.
    """
    import porespy as ps

    ps.settings.tqdm["disable"] = True
    if not pores.any():
        raise ValueError("No pore voxels: nothing to build a network from")
    vs = float(voxel_size_um)
    full_shape = pores.shape

    # pores touching the outside of the tablet, or (ROI mode) the faces of the volume
    if exterior is not None:
        near_full = dilate6(exterior) & pores
    else:
        near_full = np.zeros(full_shape, bool)
        for f in faces(near_full):
            f[...] = True
        near_full &= pores

    # SNOW needs ~80 bytes per voxel: run it on the bounding box of the pore space only
    idx = [np.flatnonzero(pores.any(axis=tuple(j for j in range(3) if j != k))) for k in range(3)]
    lo = [max(0, int(i[0]) - 1) for i in idx]
    hi = [min(n, int(i[-1]) + 2) for i, n in zip(idx, full_shape)]
    box = tuple(slice(a, b) for a, b in zip(lo, hi))
    sub_shape = tuple(b - a for a, b in zip(lo, hi))
    log.info("Network extraction on the pore-space bounding box %s (%.0f %% of the volume)",
             sub_shape, 100.0 * np.prod(sub_shape) / pores.size)
    # One voxel of solid all round; in parallel mode also round each size up to a multiple
    # of 2 x divs, because PoreSpy's chunked SNOW trims sizes that do not divide evenly.
    divs = int(ps.settings.divs) if parallel else 1
    m = 2 * divs if parallel else 1
    pad = [(1, 1 + (-(n + 2)) % m) for n in sub_shape]
    sub = np.pad(pores[box].astype(np.uint8), pad)
    snow = ps.networks.snow2(sub, boundary_width=0, voxel_size=vs * 1e-6, sigma=sigma, r_max=r_max,
                             **_serial_kwargs(ps, parallel))
    del sub
    net = {k: np.asarray(v) for k, v in snow.network.items()}
    regions = snow.regions[tuple(slice(1, 1 + n) for n in sub_shape)]
    del snow
    offset = (np.asarray(lo, float) - 1.0) * vs * 1e-6
    for k, v in net.items():  # coordinates (N, 3) back into the frame of the whole volume
        if v.ndim == 2 and v.shape[1] == 3 and v.dtype.kind == "f":
            net[k] = v + offset

    coords = net["pore.coords"] * _UM                     # (Np, 3) in z, y, x order
    conns = net["throat.conns"].astype(np.int64).reshape(-1, 2)
    n_p, n_t = coords.shape[0], conns.shape[0]
    region_label = net["pore.region_label"].astype(np.int64)

    touch = np.unique(regions[near_full[box]])
    del near_full
    surface = np.isin(region_label, touch[touch > 0])

    coordination = np.bincount(conns.ravel(), minlength=n_p)[:n_p]
    if n_t:
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components

        adj = coo_matrix((np.ones(n_t), (conns[:, 0], conns[:, 1])), shape=(n_p, n_p))
        n_clusters, cluster = connected_components(adj, directed=False)
    else:
        n_clusters, cluster = n_p, np.arange(n_p)

    pdf = pd.DataFrame({
        "pore_id": np.arange(n_p),
        "x_um": coords[:, 2], "y_um": coords[:, 1], "z_um": coords[:, 0],
        "volume_um3": net["pore.region_volume"] * _UM**3,
        "inscribed_diameter_um": net["pore.inscribed_diameter"] * _UM,
        "equivalent_diameter_um": net["pore.equivalent_diameter"] * _UM,
        "surface_area_um2": net["pore.surface_area"] * _UM**2 if "pore.surface_area" in net else np.nan,
        "coordination": coordination,
        "surface_pore": surface,
        "cluster_id": cluster,
    })
    if geom is not None:
        d = coords / vs - geom.centroid_vox
        t = d @ geom.axis
        pdf["axial_position_um"] = (t - geom.t_min + 0.5) * vs
        pdf["radial_position_um"] = np.sqrt(np.maximum((d * d).sum(1) - t * t, 0)) * vs

    def tcol(key, power=1):
        return net[key] * _UM**power if key in net else np.full(n_t, np.nan)

    tdf = pd.DataFrame({
        "throat_id": np.arange(n_t),
        "pore1": conns[:, 0], "pore2": conns[:, 1],
        "inscribed_diameter_um": tcol("throat.inscribed_diameter"),
        "equivalent_diameter_um": tcol("throat.equivalent_diameter"),
        "cross_sectional_area_um2": tcol("throat.cross_sectional_area", 2),
        "perimeter_um": tcol("throat.perimeter"),
        "total_length_um": tcol("throat.total_length"),
        "direct_length_um": tcol("throat.direct_length"),
    })

    vol = pdf["volume_um3"].to_numpy()
    vol_total = vol.sum()
    cluster_vol = np.bincount(cluster, weights=vol, minlength=n_clusters)
    cluster_n = np.bincount(cluster, minlength=n_clusters)
    big = int(np.argmax(cluster_vol))
    surface_clusters = np.unique(cluster[surface])
    stats = {
        "n_pores": n_p,
        "n_throats": n_t,
        "mean_coordination": float(coordination.mean()),
        "mean_coordination_excl_isolated": float(coordination[coordination > 0].mean()) if n_t else 0.0,
        "max_coordination": int(coordination.max()),
        "isolated_pore_fraction": float(np.mean(coordination == 0)),
        "n_clusters": int(n_clusters),
        "largest_cluster_n_pores": int(cluster_n[big]),
        "largest_cluster_volume_fraction": float(cluster_vol[big] / vol_total),
        "n_surface_pores": int(surface.sum()),
        "surface_connected_volume_fraction": float(cluster_vol[surface_clusters].sum() / vol_total),
        "pore_inscribed_diameter_um": _dist(pdf["inscribed_diameter_um"]),
        "pore_equivalent_diameter_um": _dist(pdf["equivalent_diameter_um"]),
        "throat_inscribed_diameter_um": _dist(tdf["inscribed_diameter_um"]),
        "throat_total_length_um": _dist(tdf["total_length_um"]),
    }
    if n_t:
        dp = pdf["inscribed_diameter_um"].to_numpy()
        ratio = 0.5 * (dp[conns[:, 0]] + dp[conns[:, 1]]) / tdf["inscribed_diameter_um"].to_numpy()
        stats["pore_to_throat_diameter_ratio_median"] = float(np.median(ratio))
    if envelope_volume_mm3:
        stats["pore_number_density_per_mm3"] = n_p / envelope_volume_mm3
    log.info("Network: %d pores, %d throats, mean coordination %.2f, %d clusters",
             n_p, n_t, stats["mean_coordination"], n_clusters)
    full_regions = None
    if keep_regions:
        full_regions = np.zeros(full_shape, regions.dtype)
        full_regions[box] = regions
    return PoreNetwork(pdf, tdf, stats, net, full_regions)


# ----------------------------------------------------------------------------- export

def write_vtk(path: str | Path, network: PoreNetwork) -> Path:
    """Legacy VTK polydata (opens in ParaView): pores as points, throats as lines.

    In ParaView, apply 'Glyph' (sphere, scale by inscribed_diameter_um) to the points
    and 'Tube' to the lines.
    """
    path = Path(path)
    P, T = network.pores, network.throats
    pts = P[["x_um", "y_um", "z_um"]].to_numpy(float)
    conns = T[["pore1", "pore2"]].to_numpy(np.int64)
    with open(path, "w") as fh:
        fh.write("# vtk DataFile Version 3.0\ntabpore pore network (lengths in um)\nASCII\n"
                 "DATASET POLYDATA\n")
        fh.write(f"POINTS {len(pts)} float\n")
        np.savetxt(fh, pts, fmt="%.4f")
        if len(conns):
            fh.write(f"LINES {len(conns)} {3 * len(conns)}\n")
            np.savetxt(fh, np.column_stack([np.full(len(conns), 2), conns]), fmt="%d")
        fh.write(f"POINT_DATA {len(pts)}\n")
        for col in ("inscribed_diameter_um", "equivalent_diameter_um", "volume_um3", "coordination",
                    "surface_pore", "cluster_id"):
            fh.write(f"SCALARS {col} float 1\nLOOKUP_TABLE default\n")
            np.savetxt(fh, P[col].to_numpy(float), fmt="%.6g")
        if len(conns):
            fh.write(f"CELL_DATA {len(conns)}\n")
            for col in ("inscribed_diameter_um", "total_length_um", "cross_sectional_area_um2"):
                fh.write(f"SCALARS throat_{col} float 1\nLOOKUP_TABLE default\n")
                np.savetxt(fh, np.nan_to_num(T[col].to_numpy(float)), fmt="%.6g")
    return path


def save_network(network: PoreNetwork, out_dir: str | Path, html: bool = True,
                 plotlyjs: str = "inline", title: str = "Pore network") -> list[Path]:
    """Write pores.csv, throats.csv, network_summary.json, network.vtk,
    network_openpnm.npz (SI units, for OpenPNM) and, optionally, network_3d.html."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    network.pores.to_csv(out / "pores.csv", index=False)
    network.throats.to_csv(out / "throats.csv", index=False)
    (out / "network_summary.json").write_text(json.dumps(jsonable(network.stats), indent=2))
    written += [out / "pores.csv", out / "throats.csv", out / "network_summary.json"]
    written.append(write_vtk(out / "network.vtk", network))
    np.savez_compressed(out / "network_openpnm.npz", **network.network_si)
    written.append(out / "network_openpnm.npz")
    if html:
        try:
            from .visualize import network_html

            written.append(network_html(network, out / "network_3d.html", plotlyjs=plotlyjs, title=title))
        except ImportError:
            log.warning("plotly is not installed; skipping network_3d.html (pip install plotly)")
    return written
