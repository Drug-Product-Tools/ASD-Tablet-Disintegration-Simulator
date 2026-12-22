"""Porosity metrics, spatial profiles, pore-size distribution and percolation.

All functions take boolean masks indexed (z, y, x) and a voxel size in µm.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ._utils import border_labels, edt, label, sample_coords, slab_ranges
from .segment import Segmentation

log = logging.getLogger("tabpore")


# ----------------------------------------------------------------------------- geometry

@dataclass
class TabletGeometry:
    centroid_vox: np.ndarray      # (3,) z, y, x
    axis: np.ndarray              # (3,) unit vector, compression axis in (z, y, x)
    axis_source: str
    t_min: float                  # extent along the axis, voxels relative to centroid
    t_max: float
    r_max: float                  # largest distance from the central axis, voxels
    envelope_voxels: int

    @property
    def thickness_vox(self) -> float:
        return self.t_max - self.t_min + 1.0

    @property
    def diameter_vox(self) -> float:
        return 2.0 * self.r_max + 1.0

    def to_dict(self, voxel_size_um: float) -> dict:
        mm = voxel_size_um / 1000.0
        return {
            "envelope_volume_mm3": self.envelope_voxels * mm**3,
            "thickness_mm": self.thickness_vox * mm,
            "diameter_mm": self.diameter_vox * mm,
            "compression_axis_zyx": self.axis.round(4).tolist(),
            "compression_axis_source": self.axis_source,
            "centroid_zyx_um": (self.centroid_vox * voxel_size_um).round(2).tolist(),
        }


def _iter_planes(shape, centroid, axis):
    """For each z: (z, t, r) with t the coordinate along ``axis`` and r the distance
    from the central axis line, both relative to ``centroid`` (voxels, float32)."""
    Z, Y, X = shape
    c, a = centroid, axis
    yy = (np.arange(Y, dtype=np.float32) - np.float32(c[1]))[:, None]
    xx = (np.arange(X, dtype=np.float32) - np.float32(c[2]))[None, :]
    base_t = yy * np.float32(a[1]) + xx * np.float32(a[2])
    base_r2 = yy * yy + xx * xx
    for z in range(Z):
        dz = np.float32(z - c[0])
        t = base_t + dz * np.float32(a[0])
        r = np.sqrt(np.maximum(base_r2 + dz * dz - t * t, 0.0))
        yield z, t, r


def tablet_geometry(envelope: np.ndarray, compression_axis="auto", seed: int = 0,
                    full_mode: bool = False) -> TabletGeometry:
    """Centroid, compression axis and extents of the tablet envelope.

    ``compression_axis='auto'`` uses the principal axes of the envelope: for a
    disc-shaped tablet the axis of smallest extent, for a rod-shaped compact the
    axis of largest extent (the one that differs from the other two). Give 0, 1 or
    2 to use an array axis (0 = slice direction).
    """
    shape = envelope.shape
    in_memory = isinstance(envelope, np.ndarray)
    if in_memory:
        sums = [envelope.sum(axis=tuple(j for j in range(3) if j != k), dtype=np.int64) for k in range(3)]
    else:  # a slab-readable mask (low-memory mode)
        sums = [np.zeros(shape[k], np.int64) for k in range(3)]
        for z0, z1 in slab_ranges(shape[0], 32):
            e = envelope.read(z0, z1)
            sums[0][z0:z1] = e.sum(axis=(1, 2), dtype=np.int64)
            sums[1] += e.sum(axis=(0, 2), dtype=np.int64)
            sums[2] += e.sum(axis=(0, 1), dtype=np.int64)
    n = int(sums[0].sum())
    if n == 0:
        raise ValueError("empty envelope")
    centroid = np.array([np.dot(np.arange(shape[k]), sums[k]) / n for k in range(3)], float)

    if compression_axis in ("auto", None) and full_mode:
        compression_axis = 0
    if compression_axis in ("auto", None):
        pts = (sample_coords(envelope, 400_000, seed) if in_memory
               else _sample_coords_slabs(envelope, 400_000, seed, n)) - centroid
        w, v = np.linalg.eigh(np.cov(pts.T))  # ascending eigenvalues
        rel = lambda a, b: abs(a - b) / max(a, b, 1e-12)
        if rel(w[2], w[1]) < 0.15 <= rel(w[1], w[0]):
            axis, src = v[:, 0], "auto: disc-like shape, axis of smallest extent"
        elif rel(w[1], w[0]) < 0.15 <= rel(w[2], w[1]):
            axis, src = v[:, 2], "auto: rod-like shape, axis of largest extent"
        elif rel(w[2], w[0]) < 0.15:
            axis, src = np.array([1.0, 0, 0]), "auto failed (near-isotropic shape): array axis 0"
            log.warning("Could not identify the compression axis from the tablet shape; using array "
                        "axis 0. Set compression_axis explicitly if this is wrong.")
        else:
            axis, src = v[:, 0], "auto: axis of smallest extent"
    else:
        k = int(compression_axis)
        if k not in (0, 1, 2):
            raise ValueError("compression_axis must be 'auto', 0, 1 or 2")
        axis, src = np.eye(3)[k], f"array axis {k}"
    axis = np.asarray(axis, float)
    axis /= np.linalg.norm(axis)
    if axis[np.argmax(np.abs(axis))] < 0:
        axis = -axis

    t_min, t_max, r_max = np.inf, -np.inf, 0.0
    for z, t, r in _iter_planes(shape, centroid, axis):
        if not sums[0][z]:
            continue
        e = envelope[z] if in_memory else envelope.read(z, z + 1)[0]
        if not e.any():
            continue
        te = t[e]
        t_min, t_max = min(t_min, float(te.min())), max(t_max, float(te.max()))
        r_max = max(r_max, float(r[e].max()))
    return TabletGeometry(centroid, axis, src, t_min, t_max, r_max, n)


def _sample_coords_slabs(mask, n: int, seed: int, total: int) -> np.ndarray:
    """:func:`tabpore._utils.sample_coords` for a slab-readable mask (same draw, same points)."""
    from .lowmem import gather_flat

    shape = mask.shape
    size = int(np.prod(shape))
    if total <= n:
        idx = np.concatenate([np.flatnonzero(mask.read(a, b)) + a * shape[1] * shape[2]
                              for a, b in slab_ranges(shape[0], 32)])
    else:
        rng = np.random.default_rng(seed)
        draw = min(size, int(n * size / total * 1.2) + 1000)
        cand = rng.integers(0, size, draw)
        idx = cand[gather_flat(mask.read, shape, cand).astype(bool)]
    return np.stack(np.unravel_index(idx, shape), axis=1).astype(np.float64)


# ----------------------------------------------------------------------------- porosity

def open_pore_mask(pores: np.ndarray, exterior: np.ndarray | None, connectivity: int = 6) -> np.ndarray:
    """Pores connected to the outside.

    With an exterior (whole tablet): pores connected through pore space to the air
    around the tablet. Without one (ROI mode): pores connected to the volume faces,
    as in CTAn's definition for a volume of interest.
    """
    space = pores if exterior is None else (pores | exterior)
    lab, n = label(space, connectivity)
    if n == 0:
        return np.zeros(pores.shape, bool)
    # Every exterior component touches the array border (fill_holes guarantees it),
    # so the labels found on the faces are exactly the 'outside' ones.
    is_open = border_labels(lab, n)
    return is_open[lab] & pores


def porosity_metrics(seg: Segmentation, voxel_size_um: float, depth: np.ndarray | None = None,
                     shell_vox: float = 5, connectivity: int = 6) -> tuple[dict, np.ndarray]:
    """Total, core, open and closed porosity plus closed-pore statistics.

    Returns (metrics dict, open-pore mask).
    """
    env, pores = seg.envelope, seg.pores
    n_env = int(np.count_nonzero(env))
    n_pore = int(np.count_nonzero(pores))
    vox_mm3 = (voxel_size_um / 1000.0) ** 3
    out: dict = {
        "total_percent": 100.0 * n_pore / n_env,
        "pore_volume_mm3": n_pore * vox_mm3,
        "solid_volume_mm3": (n_env - n_pore) * vox_mm3,
        "envelope_voxels": n_env,
        "pore_voxels": n_pore,
        "small_pores_removed_voxels": int(seg.removed_pore_voxels),
    }

    if depth is not None and shell_vox > 0:
        core = depth > shell_vox
        n_core = int(np.count_nonzero(core))
        out["core_percent"] = 100.0 * np.count_nonzero(pores & core) / n_core if n_core else float("nan")
        out["shell_excluded_um"] = shell_vox * voxel_size_um
        del core
    else:
        out["core_percent"] = out["total_percent"]
        out["shell_excluded_um"] = 0.0

    open_mask = open_pore_mask(pores, seg.exterior, connectivity)
    n_open = int(np.count_nonzero(open_mask))
    out["open_percent"] = 100.0 * n_open / n_env
    out["closed_percent"] = 100.0 * (n_pore - n_open) / n_env
    out["open_fraction_of_pores"] = n_open / n_pore if n_pore else float("nan")

    lab, n_closed = label(pores & ~open_mask, connectivity)
    out["n_closed_pores"] = n_closed
    if n_closed:
        sizes = np.bincount(lab.ravel())[1:]
        esd = (6.0 * sizes * voxel_size_um**3 / np.pi) ** (1.0 / 3.0)
        out["closed_pore_esd_um"] = {
            "mean": float(esd.mean()), "median": float(np.median(esd)), "max": float(esd.max())}
    out["connectivity"] = connectivity
    return out, open_mask


def porosity_profiles(pores: np.ndarray, envelope: np.ndarray, geom: TabletGeometry,
                      voxel_size_um: float, depth: np.ndarray | None = None,
                      nbins: int = 40) -> pd.DataFrame:
    """Porosity along the compression axis, from the central axis outwards, and with
    depth below the tablet surface (the last needs ``depth``, the distance map of
    the envelope). Long-format table: profile, position_um, porosity_percent, ..."""
    t0 = geom.t_min - 0.5
    dt_bin = (geom.t_max + 0.5 - t0) / nbins
    dr_bin = (geom.r_max + 0.5) / nbins
    acc = {k: np.zeros((2, nbins), np.int64) for k in ("axial", "radial")}
    for z, t, r in _iter_planes(envelope.shape, geom.centroid_vox, geom.axis):
        e = envelope[z]
        if not e.any():
            continue
        p = pores[z] & e
        ti = np.clip(((t - t0) / dt_bin).astype(np.int64), 0, nbins - 1)
        ri = np.clip((r / dr_bin).astype(np.int64), 0, nbins - 1)
        for key, idx in (("axial", ti), ("radial", ri)):
            acc[key][0] += np.bincount(idx[e], minlength=nbins)
            acc[key][1] += np.bincount(idx[p], minlength=nbins)
    frames = []
    for key, width in (("axial", dt_bin), ("radial", dr_bin)):
        pos = (np.arange(nbins) + 0.5) * width * voxel_size_um
        frames.append(_profile_frame(key, pos, acc[key]))

    if depth is not None:
        dmax = float(np.max(depth[np.isfinite(depth)])) if np.isfinite(depth).any() else 0.0
        if dmax > 0:
            dd_bin = dmax / nbins
            cnt = np.zeros((2, nbins), np.int64)
            for z0, z1 in slab_ranges(envelope.shape[0], 16):
                e = envelope[z0:z1]
                if not e.any():
                    continue
                di = np.clip((depth[z0:z1] / dd_bin).astype(np.int64), 0, nbins - 1)
                cnt[0] += np.bincount(di[e], minlength=nbins)
                cnt[1] += np.bincount(di[pores[z0:z1] & e], minlength=nbins)
            pos = (np.arange(nbins) + 0.5) * dd_bin * voxel_size_um
            frames.append(_profile_frame("depth", pos, cnt))
    return pd.concat(frames, ignore_index=True)


def _profile_frame(name, pos, cnt) -> pd.DataFrame:
    with np.errstate(invalid="ignore", divide="ignore"):
        phi = np.where(cnt[0] > 0, 100.0 * cnt[1] / cnt[0], np.nan)
    return pd.DataFrame({"profile": name, "position_um": pos, "porosity_percent": phi,
                         "envelope_voxels": cnt[0], "pore_voxels": cnt[1]})


# ----------------------------------------------------------------------------- pore size

def local_thickness_radii(dmax: float, sizes: int = 25) -> np.ndarray:
    """The radii (voxels, descending) at which local thickness is evaluated."""
    return np.unique(np.round(np.logspace(np.log10(dmax), 0, max(int(sizes), 2)), 3))[::-1]


def local_thickness(mask: np.ndarray, sizes: int = 25) -> np.ndarray:
    """Local thickness (Hildebrand & Rüegsegger 1997) as a radius map in voxels.

    Each voxel gets the radius of the largest ball that fits inside the mask and
    contains it. Radii are evaluated at ``sizes`` log-spaced values between the
    largest distance-transform value and 1 voxel.

    Computed by painting each maximal ball once (compiled kernel), which gives exactly the
    result of the per-radius definition (:func:`_local_thickness_reference`, one distance
    transform per radius) at a fraction of the run time.
    """
    from ._kernels import paint_local_thickness

    dt = edt(mask)
    out = np.zeros(mask.shape, np.float32)
    dmax = float(dt.max()) if dt.size else 0.0
    if dmax <= 0:
        return out
    asc = np.ascontiguousarray(local_thickness_radii(dmax, sizes)[::-1], np.float64)
    ridx = np.empty(mask.shape, np.int16)
    for z in range(mask.shape[0]):  # plane by plane: the float64 copy stays small
        ridx[z] = np.searchsorted(asc, dt[z].astype(np.float64), side="right") - 1
    del dt
    m = np.ascontiguousarray(mask, dtype=bool)
    paint_local_thickness(ridx, asc, m, out, 0, m.shape[0])
    del ridx
    out[m & (out == 0)] = 1.0  # remaining sub-voxel features
    return out


def _local_thickness_reference(mask: np.ndarray, sizes: int = 25) -> np.ndarray:
    """Local thickness by its definition: one distance transform per radius (slow)."""
    dt = edt(mask)
    out = np.zeros(mask.shape, np.float32)
    dmax = float(dt.max()) if dt.size else 0.0
    if dmax <= 0:
        return out
    for r in local_thickness_radii(dmax, sizes):
        seeds = dt >= r
        if not seeds.any():
            continue
        covered = edt(~seeds) < r
        out[covered & mask & (out == 0)] = r
    out[mask & (out == 0)] = 1.0  # remaining sub-voxel features
    return out


def psd_from_counts(radius_counts: dict, voxel_size_um: float):
    """Pore size table and summary from {local-thickness radius (voxels): voxel count}."""
    if not radius_counts:
        return pd.DataFrame(columns=["diameter_um", "volume_fraction", "cumulative_fraction"]), {}
    r = np.array(sorted(radius_counts), np.float32)
    c = np.array([radius_counts[float(v)] for v in r.tolist()], np.int64)
    d = 2.0 * r.astype(np.float64) * voxel_size_um
    vals, inv = np.unique(np.round(d, 6), return_inverse=True)
    counts = np.bincount(inv, weights=c).astype(np.int64)
    frac = counts / counts.sum()
    cum = np.cumsum(frac)
    table = pd.DataFrame({"diameter_um": vals, "volume_fraction": frac, "cumulative_fraction": cum})

    def quantile(q):
        return float(vals[min(np.searchsorted(cum, q), len(vals) - 1)])

    summary = {"mean_thickness_um": float(np.dot(d, c) / c.sum()), "d10_um": quantile(0.10),
               "d50_um": quantile(0.50), "d90_um": quantile(0.90), "max_um": float(vals[-1])}
    return table, summary


def pore_size_distribution(pores: np.ndarray, voxel_size_um: float, sizes: int = 25):
    """Volume-weighted pore size (local thickness) distribution.

    Returns (table, summary): the table has one row per evaluated diameter with the
    fraction of pore volume at that local diameter; the summary holds the
    volume-weighted mean and the D10/D50/D90 diameters in µm.
    """
    if not pores.any():
        return psd_from_counts({}, voxel_size_um)
    lt = local_thickness(pores, sizes)
    vals, cnt = np.unique(lt[pores], return_counts=True)
    del lt
    return psd_from_counts({float(v): int(c) for v, c in zip(vals.tolist(), cnt.tolist())}, voxel_size_um)


# ----------------------------------------------------------------------------- percolation

def percolation_through_thickness(pores: np.ndarray, envelope: np.ndarray, geom: TabletGeometry,
                                  depth: np.ndarray | None, shell_vox: float = 5,
                                  connectivity: int = 6) -> dict:
    """Is there a continuous pore path from one face of the tablet to the other?

    Whole tablet: pores in the core (deeper than ``shell_vox``, so that surface
    roughness filled in by the envelope closing cannot short-circuit around the
    outside) are labelled; a cluster percolates if it reaches the core boundary
    under both the top and the bottom face (outward normal within 45° of the
    compression axis). ROI mode: the two volume faces normal to the axis are used.
    """
    if depth is None:  # ROI mode: opposite faces of the array
        k = int(np.argmax(np.abs(geom.axis)))
        lab, n = label(pores, connectivity)
        top = np.unique(np.take(lab, 0, axis=k))
        bottom = np.unique(np.take(lab, -1, axis=k))
        region_pore_voxels = int(np.count_nonzero(pores))
    else:
        core = depth > shell_vox
        region = pores & core
        band = core & (depth <= shell_vox + 1.0)  # one-voxel layer at the core boundary
        bz, by, bx = np.nonzero(band)
        del band
        Z, Y, X = depth.shape

        def diff(dz, dy, dx):
            return (depth[np.clip(bz + dz, 0, Z - 1), np.clip(by + dy, 0, Y - 1), np.clip(bx + dx, 0, X - 1)]
                    - depth[np.clip(bz - dz, 0, Z - 1), np.clip(by - dy, 0, Y - 1), np.clip(bx - dx, 0, X - 1)])

        grad = np.stack([diff(2, 0, 0), diff(0, 2, 0), diff(0, 0, 2)], axis=1)
        grad[~np.isfinite(grad)] = 0.0
        norm = np.linalg.norm(grad, axis=1)
        norm[norm == 0] = 1.0
        cos = -(grad @ geom.axis) / norm  # outward normal . axis
        lab, n = label(region, connectivity)
        is_top, is_bottom = cos > np.cos(np.pi / 4), cos < -np.cos(np.pi / 4)
        top = np.unique(lab[bz[is_top], by[is_top], bx[is_top]])
        bottom = np.unique(lab[bz[is_bottom], by[is_bottom], bx[is_bottom]])
        region_pore_voxels = int(np.count_nonzero(region))
        del core, region
    top, bottom = top[top > 0], bottom[bottom > 0]
    perc = np.intersect1d(top, bottom)
    if n and perc.size:
        sizes = np.bincount(lab.ravel(), minlength=n + 1)
        perc_vox = int(sizes[perc].sum())
    else:
        perc_vox = 0
    return {
        "percolates": bool(perc.size),
        "n_percolating_clusters": int(perc.size),
        "percolating_fraction_of_pores": perc_vox / region_pore_voxels if region_pore_voxels else 0.0,
        "region": "volume faces along the axis" if depth is None else f"core (> {shell_vox:g} voxels deep)",
        "connectivity": connectivity,
    }


# ----------------------------------------------------------------------------- density

def density_porosity(envelope_volume_mm3: float, mass_mg: float, true_density_g_cm3: float,
                     ct_porosity_percent: float | None = None) -> dict:
    """Total porosity from tablet mass, CT envelope volume and true density.

    porosity = 1 - mass / (true_density * envelope_volume); g/cm³ equals mg/mm³.
    The difference to the CT porosity is porosity finer than the CT can resolve.
    """
    solid_fraction = mass_mg / (true_density_g_cm3 * envelope_volume_mm3)
    out = {
        "mass_mg": mass_mg,
        "true_density_g_cm3": true_density_g_cm3,
        "apparent_density_g_cm3": mass_mg / envelope_volume_mm3,
        "solid_fraction": solid_fraction,
        "total_porosity_percent": 100.0 * (1.0 - solid_fraction),
    }
    if ct_porosity_percent is not None:
        out["sub_resolution_porosity_percent"] = out["total_porosity_percent"] - ct_porosity_percent
    if solid_fraction > 1:
        log.warning("Solid fraction > 1 (%.3f): check mass, true density and that the whole tablet "
                    "is in the volume", solid_fraction)
    return out
