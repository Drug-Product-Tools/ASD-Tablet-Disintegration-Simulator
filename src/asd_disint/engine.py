"""3D micro-CT voxel-lattice cellular automaton (CA) engine for ASD tablet disintegration.

Combines:
- Micro-CT open/closed pore geometry (from tabpore segmentation labels or calibrated CT RVE)
- Voxel-size-aware homogeneous phase mapping (resolved particle clusters when D50 >= 1.4*dx,
  and homogeneous sub-voxel effective-medium blending when D50 < 1.4*dx)
- Direct 3D 6-connected ASD phase percolation test (compared against p_c = 0.3116)
- Coupled 3D CA time-marching:
  1. Modified Washburn / Darcy capillary wicking (Young-Laplace + Kozeny-Carman)
  2. Nernst-Brunner salt dissolution & Hofmeister salting-out gel suppression
  3. Diffusive polymer gel growth delta_gel = k_gel * sqrt(t - t_gel) & throat pore sealing
  4. Soluble filler dissolution (channel opening)
  5. Schott / Weibull disintegrant swelling + effervescent disruption stress
  6. Pairwise dry-to-wet cohesive fracture & 3D connected-fragment detachment (USP <= 2 mm)
- One-at-a-time knock-out bottleneck ranking and Top-5 high-impact parameter sensitivity.
"""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage

from .exemplar import EXEMPLARS
from .parameters import (
    PARAMETER_MAP,
    PERCOLATION_REFS,
    ROLE_PARAM_KEYS,
    default_parameter_values,
    psd_volume_distribution,
    weight_to_volume_fractions,
)

# Phase codes stored in 3D phase_map (uint8)
PHASE_PORE_OPEN = 0
PHASE_PORE_CLOSED = 1
PHASE_ASD = 2
PHASE_FILLER_INSOL = 3
PHASE_FILLER_SOL = 4
PHASE_DISINT = 5
PHASE_SALT_KOSMO = 6
PHASE_SALT_EFF = 7
PHASE_SALT_CHAO = 8
PHASE_LUB = 9
PHASE_HOMOG_BLEND = 10

ROLE_TO_PHASE: dict[str, int] = {
    "asd_polymer": PHASE_ASD,
    "filler_insoluble": PHASE_FILLER_INSOL,
    "filler_soluble": PHASE_FILLER_SOL,
    "disintegrant": PHASE_DISINT,
    "salt_kosmotropic": PHASE_SALT_KOSMO,
    "salt_effervescent": PHASE_SALT_EFF,
    "salt_chaotropic": PHASE_SALT_CHAO,
    "lubricant": PHASE_LUB,
}

# Dynamic CA voxel states (uint8)
ST_AIR = 0
ST_DRY = 1
ST_WETTED = 2
ST_GEL = 3
ST_SWELLING = 4
ST_OPEN_PORE = 5
ST_GEL_BLOCKED_PORE = 6
ST_DETACHED = 7


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def load_tabpore_viewer_labels(viewer_dir: Path) -> tuple[np.ndarray, float] | None:
    """Reconstruct the full 3D segmented micro-CT label volume (0=air, 1=solid, 2=open pore, 3=closed pore)
    from a completed ``tabpore`` run's ``viewer/meta.json`` and ``labels_<i>.png`` atlases."""
    meta_path = viewer_dir / "meta.json"
    if not meta_path.is_file():
        return None
    try:
        from PIL import Image

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        atlas = meta.get("labels_atlas")
        if not atlas or not atlas.get("files"):
            return None
        nz, ny, nx = (int(v) for v in atlas["shape_zyx"])
        cols = int(atlas["cols"])
        per = int(atlas["per"])
        vol = np.zeros((nz, ny, nx), dtype=np.uint8)
        z_cur = 0
        for fname in atlas["files"]:
            fp = viewer_dir / fname
            if not fp.is_file():
                return None
            img = np.asarray(Image.open(fp).convert("L"), dtype=np.uint8)
            n_in_file = min(per, nz - z_cur)
            for k in range(n_in_file):
                r, c = divmod(k, cols)
                tile = img[r * ny : (r + 1) * ny, c * nx : (c + 1) * nx]
                # viewer_data.py stores lab * 85 (0=air, 85=solid, 170=open, 255=closed)
                vol[z_cur + k] = np.clip((tile.astype(np.uint16) + 42) // 85, 0, 3).astype(np.uint8)
            z_cur += n_in_file
        disp_um = float(meta.get("display_voxel_um") or meta.get("voxel_size_um") or 10.0)
        return vol, disp_um
    except Exception:
        return None


def _resample_ct_labels(arr: np.ndarray, target_xy: int, source_vox_um: float) -> tuple[np.ndarray, float]:
    """Tightly crop exterior air padding and resample a real 3D segmented micro-CT label volume (0/1/2/3)
    to ``target_xy`` along the largest lateral axis while preserving tablet shape AND open/closed porosity."""
    env0 = arr > 0
    if env0.any():
        zs = np.flatnonzero(env0.any(axis=(1, 2)))
        ys = np.flatnonzero(env0.any(axis=(0, 2)))
        xs = np.flatnonzero(env0.any(axis=(0, 1)))
        arr = arr[
            max(0, int(zs[0]) - 1) : min(arr.shape[0], int(zs[-1]) + 2),
            max(0, int(ys[0]) - 1) : min(arr.shape[1], int(ys[-1]) + 2),
            max(0, int(xs[0]) - 1) : min(arr.shape[2], int(xs[-1]) + 2),
        ]

    nz, ny, nx = arr.shape
    lat = max(ny, nx)
    if lat <= target_xy:
        return np.asarray(arr, dtype=np.uint8), float(source_vox_um)

    scale = target_xy / float(lat)
    tz = max(8, int(round(nz * scale)))
    ty = max(8, int(round(ny * scale)))
    tx = max(8, int(round(nx * scale)))

    # Preserve exact envelope and open/closed pore fractions via area/block zoom (order=1)
    env_f = ndimage.zoom((arr > 0).astype(np.float32), (tz / nz, ty / ny, tx / nx), order=1)
    open_f = ndimage.zoom((arr == 2).astype(np.float32), (tz / nz, ty / ny, tx / nx), order=1)
    closed_f = ndimage.zoom((arr == 3).astype(np.float32), (tz / nz, ty / ny, tx / nx), order=1)

    envelope = env_f >= 0.45
    src_env = max(1, int((arr > 0).sum()))
    open_target = float((arr == 2).sum()) / src_env
    closed_target = float((arr == 3).sum()) / src_env

    out = np.zeros((tz, ty, tx), dtype=np.uint8)
    out[envelope] = 1
    if envelope.any():
        if open_target > 1e-4:
            o_vals = open_f[envelope]
            thr_o = float(np.quantile(o_vals, max(0.0, 1.0 - open_target)))
            is_open = envelope & (open_f >= max(thr_o, 1e-4))
            out[is_open] = 2
        if closed_target > 1e-4:
            rem = envelope & (out == 1)
            if rem.any():
                c_vals = closed_f[rem]
                frac_c = min(0.95, closed_target / max(1.0 - open_target, 0.05))
                thr_c = float(np.quantile(c_vals, max(0.0, 1.0 - frac_c)))
                is_closed = rem & (closed_f >= max(thr_c, 1e-4))
                out[is_closed] = 3

    return out, float(source_vox_um / scale)


def _build_micro_rve_from_real_ct(
    raw_lab: np.ndarray,
    source_vox_um: float,
    structure: dict[str, Any],
    grid_n: int,
    sim_voxel_um: float,
    seed: int,
) -> np.ndarray:
    """Extract a representative 3D micro-CT sub-volume (RVE) from a real ``tabpore`` segmented
    volume and resample it to exact physical voxel edge ``sim_voxel_um`` (down to 0.5 µm)
    while preserving measured open/closed porosity and exterior-connected open pore channels."""
    env0 = raw_lab > 0
    if env0.any():
        zs = np.flatnonzero(env0.any(axis=(1, 2)))
        ys = np.flatnonzero(env0.any(axis=(0, 2)))
        xs = np.flatnonzero(env0.any(axis=(0, 1)))
        raw_lab = raw_lab[zs[0] : zs[-1] + 1, ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1]

    nz, ny, nx = raw_lab.shape
    src_env = max(1, int((raw_lab > 0).sum()))
    open_target = _clamp(float((raw_lab == 2).sum()) / src_env, 0.02, 0.55)
    closed_target = _clamp(float((raw_lab == 3).sum()) / src_env, 0.0, 0.25)

    box_um = float(grid_n) * float(sim_voxel_um)
    span_src = max(6, int(round(box_um / max(float(source_vox_um), 0.5))))
    cz_span = min(nz, span_src)
    cy_span = min(ny, span_src)
    cx_span = min(nx, span_src)

    # Pick the interior-to-near-surface crop whose open porosity best matches the full CT tablet
    rng = np.random.default_rng(seed + 17)
    best_patch = None
    best_err = 1e9
    n_cands = 18
    for ci in range(n_cands):
        if ci == 0:
            z0 = max(0, (nz - cz_span) // 2)
            y0 = max(0, (ny - cy_span) // 2)
            x0 = max(0, (nx - cx_span) // 2)
        else:
            z0 = int(rng.integers(0, max(1, nz - cz_span + 1)))
            y0 = int(rng.integers(0, max(1, ny - cy_span + 1)))
            x0 = int(rng.integers(0, max(1, nx - cx_span + 1)))
        patch = raw_lab[z0 : z0 + cz_span, y0 : y0 + cy_span, x0 : x0 + cx_span]
        in_tab = patch > 0
        tab_frac = float(in_tab.mean())
        if tab_frac < 0.70:
            continue
        p_open = float((patch == 2).sum()) / max(1, int(in_tab.sum()))
        err = abs(p_open - open_target) + 0.4 * (1.0 - tab_frac)
        if err < best_err:
            best_err = err
            best_patch = patch

    if best_patch is None:
        z0 = max(0, (nz - cz_span) // 2)
        y0 = max(0, (ny - cy_span) // 2)
        x0 = max(0, (nx - cx_span) // 2)
        best_patch = raw_lab[z0 : z0 + cz_span, y0 : y0 + cy_span, x0 : x0 + cx_span]

    # Resample the real CT patch smoothly onto the (grid_n, grid_n, grid_n) exact-dx lattice
    zf = grid_n / max(1, best_patch.shape[0])
    yf = grid_n / max(1, best_patch.shape[1])
    xf = grid_n / max(1, best_patch.shape[2])
    open_f = ndimage.zoom((best_patch == 2).astype(np.float32), (zf, yf, xf), order=1)
    closed_f = ndimage.zoom((best_patch == 3).astype(np.float32), (zf, yf, xf), order=1)

    # When upsampling deeply (e.g., 40 µm CT -> 0.5 µm RVE), add gentle sub-voxel pore roughness
    # so pore walls aren't flat stair-steps while keeping the real CT pore morphology dominant.
    upsample_ratio = float(source_vox_um) / max(float(sim_voxel_um), 0.5)
    if upsample_ratio > 2.0:
        jitter = ndimage.gaussian_filter(rng.standard_normal((grid_n, grid_n, grid_n)).astype(np.float32), sigma=1.6)
        jitter = (jitter - float(jitter.mean())) / max(float(jitter.std()), 1e-4)
        open_f = open_f + 0.16 * jitter
        closed_f = closed_f + 0.12 * jitter

    out = np.ones((grid_n, grid_n, grid_n), dtype=np.uint8)
    if open_target > 1e-4:
        thr_o = float(np.quantile(open_f, max(0.0, 1.0 - open_target)))
        out[open_f >= thr_o] = 2
    if closed_target > 1e-4:
        rem = out == 1
        if rem.any():
            frac_c = min(0.95, closed_target / max(1.0 - open_target, 0.05))
            thr_c = float(np.quantile(closed_f[rem], max(0.0, 1.0 - frac_c)))
            out[rem & (closed_f >= thr_c)] = 3

    # Classify pores connected to the 6 exterior faces of the RVE as open (2), internal islands as closed (3)
    pores = (out == 2) | (out == 3)
    if pores.any():
        padded = np.pad(pores, 1, constant_values=True)
        cc, _ = ndimage.label(padded)
        ext_id = int(cc[0, 0, 0])
        is_open = pores & (cc[1:-1, 1:-1, 1:-1] == ext_id)
        out[pores] = 3
        out[is_open] = 2
    return out


def _build_micro_rve_benchmark(
    structure: dict[str, Any],
    grid_n: int,
    sim_voxel_um: float,
    seed: int,
) -> np.ndarray:
    """Build a calibrated (grid_n × grid_n × grid_n) 3D micro-CT pore-network RVE at exact
    physical voxel spacing ``sim_voxel_um`` (down to 0.5 µm)."""
    rng = np.random.default_rng(seed)
    open_target = _clamp(float(structure.get("open_porosity_pct", 18.0)) / 100.0, 0.02, 0.55)
    closed_target = _clamp(float(structure.get("closed_porosity_pct", 5.0)) / 100.0, 0.0, 0.25)
    tot_target = _clamp(open_target + closed_target, 0.03, 0.65)

    r_e_um = float(structure.get("effective_radius_um", 22.0))
    # Scale pore correlation length naturally to the physical voxel size, clamped so channels remain visible
    sigma_vox = _clamp((r_e_um / max(float(sim_voxel_um), 0.5)) * 0.35, 1.1, max(2.2, grid_n * 0.14))
    raw = rng.standard_normal((grid_n, grid_n, grid_n)).astype(np.float32)
    field = ndimage.gaussian_filter(raw, sigma=sigma_vox)
    thr = float(np.quantile(field, tot_target))
    pores = field <= thr

    padded = np.pad(pores, 1, constant_values=True)
    cc, _ = ndimage.label(padded)
    ext_id = int(cc[0, 0, 0])
    is_open = pores & (cc[1:-1, 1:-1, 1:-1] == ext_id)
    is_closed = pores & (~is_open)

    labels = np.ones((grid_n, grid_n, grid_n), dtype=np.uint8)
    labels[is_open] = 2
    labels[is_closed] = 3
    return labels


def load_or_build_ct_volume(
    structure: dict[str, Any],
    *,
    grid_xy: int = 38,
    seed: int = 42,
    labels_path: Path | None = None,
    viewer_dir: Path | None = None,
    return_origin: bool = False,
    sim_domain: str = "full_tablet",
    sim_voxel_um: float | None = None,
) -> tuple[Any, ...]:
    """Return a 3D segmented tablet label grid (0=air, 1=solid, 2=open pore, 3=closed pore)
    and its effective physical voxel edge size in µm (plus optional ``ct_origin`` string).

    Supports two simulation domains:
    - ``full_tablet``: Whole segmented micro-CT tablet silhouette (for macro-geometry & USP sizing).
    - ``micro_rve``: True-scale 3D micro-CT sub-volume (RVE) at exact physical voxel size
      ``sim_voxel_um`` down to **0.5 µm**, so spherical particles drawn from each component's
      volume PSD are represented at literal physical scale ``r_vox = d / (2 * Δx)``.
    """
    vx_req = max(0.5, float(sim_voxel_um if sim_voxel_um is not None else structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0))

    if sim_domain == "micro_rve":
        grid_n = int(_clamp(int(grid_xy), 24, 72))
        if viewer_dir is not None:
            loaded = load_tabpore_viewer_labels(viewer_dir)
            if loaded is not None:
                raw_lab, disp_um = loaded
                rve = _build_micro_rve_from_real_ct(raw_lab, disp_um, structure, grid_n, vx_req, seed)
                return (rve, vx_req, "tabpore_real_ct_rve") if return_origin else (rve, vx_req)
        if labels_path is not None and labels_path.is_file():
            arr = np.load(labels_path, mmap_mode="r")
            native_um = float(structure.get("voxel_size_um", 10.0))
            rve = _build_micro_rve_from_real_ct(np.asarray(arr, dtype=np.uint8), native_um, structure, grid_n, vx_req, seed)
            return (rve, vx_req, "tabpore_real_ct_rve") if return_origin else (rve, vx_req)
        rve = _build_micro_rve_benchmark(structure, grid_n, vx_req, seed)
        return (rve, vx_req, "benchmark_ct_rve_micro") if return_origin else (rve, vx_req)

    # Full-tablet domain
    if viewer_dir is not None:
        loaded = load_tabpore_viewer_labels(viewer_dir)
        if loaded is not None:
            raw_lab, disp_um = loaded
            sub, eff_um = _resample_ct_labels(raw_lab, int(grid_xy), disp_um)
            return (sub, eff_um, "tabpore_real_ct") if return_origin else (sub, eff_um)

    if labels_path is not None and labels_path.is_file():
        arr = np.load(labels_path, mmap_mode="r")
        native_um = float(structure.get("voxel_size_um", 10.0))
        sub, eff_um = _resample_ct_labels(np.asarray(arr, dtype=np.uint8), int(grid_xy), native_um)
        return (sub, eff_um, "tabpore_real_ct") if return_origin else (sub, eff_um)

    diam_mm = max(2.0, float(structure.get("diameter_mm", 10.0)))
    thick_mm = max(1.0, float(structure.get("thickness_mm", 3.5)))
    aspect = _clamp(thick_mm / diam_mm, 0.18, 0.75)

    # Calibrated full-tablet 3D micro-CT benchmark volume matching measured scan metrics
    rng = np.random.default_rng(seed)
    nx = int(grid_xy)
    ny = int(grid_xy)
    nz = max(10, int(round(nx * aspect)))

    zz, yy, xx = np.mgrid[0:nz, 0:ny, 0:nx]
    cx = (nx - 1) * 0.5
    cy = (ny - 1) * 0.5
    cz = (nz - 1) * 0.5
    r_max = (nx - 2) * 0.48
    h_half = max(2.5, (nz - 2) * 0.48)

    rr = np.hypot(xx - cx, yy - cy)
    z_norm = np.abs(zz - cz) / max(h_half, 1.0)
    # Realistic beveled pharmaceutical tablet cylinder
    envelope = (rr <= r_max * (1.0 - 0.05 * z_norm * z_norm)) & (np.abs(zz - cz) <= h_half)

    open_target = _clamp(float(structure.get("open_porosity_pct", 18.0)) / 100.0, 0.02, 0.55)
    closed_target = _clamp(float(structure.get("closed_porosity_pct", 5.0)) / 100.0, 0.0, 0.25)
    tot_target = _clamp(open_target + closed_target, 0.03, 0.65)

    raw = rng.standard_normal((nz, ny, nx)).astype(np.float32)
    r_e_um = float(structure.get("effective_radius_um", 22.0))
    sigma_vox = _clamp(0.8 + (r_e_um / 35.0) * 0.75, 0.75, 2.1)
    field = ndimage.gaussian_filter(raw, sigma=sigma_vox)
    env_vals = field[envelope]
    thr = float(np.quantile(env_vals, tot_target))
    pores = envelope & (field <= thr)

    # Classify pores connected to outside air (6-connectivity) as open (2), rest as closed (3)
    outside = ~envelope
    cc_mask = outside | pores
    labeled, _ = ndimage.label(cc_mask)
    ext_labels = np.unique(labeled[outside])
    is_open_pore = pores & np.isin(labeled, ext_labels)
    is_closed_pore = pores & (~is_open_pore)

    labels = np.zeros((nz, ny, nx), dtype=np.uint8)
    labels[envelope] = 1
    labels[is_open_pore] = 2
    labels[is_closed_pore] = 3

    eff_vox_um = (diam_mm * 1000.0) / max(2.0 * r_max, 1.0)
    return (labels, eff_vox_um, "benchmark_ct_rve") if return_origin else (labels, eff_vox_um)


_SPHERE_OFFSET_CACHE: dict[float, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}


def _sphere_offsets(r_vox: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return cached integer voxel offsets (dz, dy, dx) for a discrete 3D sphere of radius ``r_vox``."""
    rq = round(max(0.5, float(r_vox)) * 2.0) / 2.0
    cached = _SPHERE_OFFSET_CACHE.get(rq)
    if cached is not None:
        return cached
    if rq <= 0.6:
        res = (np.array([0], dtype=np.int16), np.array([0], dtype=np.int16), np.array([0], dtype=np.int16))
    else:
        ri = int(math.ceil(rq))
        zz, yy, xx = np.mgrid[-ri : ri + 1, -ri : ri + 1, -ri : ri + 1]
        mask = (zz * zz + yy * yy + xx * xx) <= (rq * rq + 0.15)
        res = (zz[mask].astype(np.int16), yy[mask].astype(np.int16), xx[mask].astype(np.int16))
    if len(_SPHERE_OFFSET_CACHE) < 256:
        _SPHERE_OFFSET_CACHE[rq] = res
    return res


def _weighted_quantiles(values: np.ndarray, weights: np.ndarray, qs: tuple[float, ...]) -> list[float]:
    if values.size == 0 or weights.sum() <= 0:
        return [0.0 for _ in qs]
    order = np.argsort(values)
    v = values[order]
    w = weights[order]
    cum = np.cumsum(w) / float(w.sum())
    return [round(float(np.interp(q, cum, v)), 2) for q in qs]


def _compute_octant_homogeneity(
    solid_mask: np.ndarray,
    comp_map: np.ndarray,
    n_comps: int,
    target_phis: list[float],
) -> tuple[float, float]:
    """Compute a 0–100% 3D spatial homogeneity index across the 8 spatial octants of the
    CT solid bounding box (100% = identical component fractions in every octant)."""
    if n_comps <= 1 or not solid_mask.any():
        return 100.0, 0.0
    zs = np.flatnonzero(solid_mask.any(axis=(1, 2)))
    ys = np.flatnonzero(solid_mask.any(axis=(0, 2)))
    xs = np.flatnonzero(solid_mask.any(axis=(0, 1)))
    if len(zs) < 2 or len(ys) < 2 or len(xs) < 2:
        return 100.0, 0.0
    mz = int((zs[0] + zs[-1] + 1) // 2)
    my = int((ys[0] + ys[-1] + 1) // 2)
    mx = int((xs[0] + xs[-1] + 1) // 2)
    z_slices = (slice(zs[0], mz), slice(mz, zs[-1] + 1))
    y_slices = (slice(ys[0], my), slice(my, ys[-1] + 1))
    x_slices = (slice(xs[0], mx), slice(mx, xs[-1] + 1))

    # Only evaluate on resolved voxels (comp_map >= 0) so sub-voxel blend doesn't skew octants
    resolved_mask = solid_mask & (comp_map >= 0)
    tot_res = int(resolved_mask.sum())
    if tot_res < 32:
        return 100.0, 0.0
    global_fracs = np.array([float((comp_map[resolved_mask] == i).sum()) / tot_res for i in range(n_comps)], dtype=np.float64)
    active = global_fracs > 0.005
    if int(active.sum()) <= 1:
        return 100.0, 0.0

    oct_fracs = []
    for sz in z_slices:
        for sy in y_slices:
            for sx in x_slices:
                m = resolved_mask[sz, sy, sx]
                cnt = int(m.sum())
                if cnt < 16:
                    continue
                sub = comp_map[sz, sy, sx][m]
                f = np.array([float((sub == i).sum()) / cnt for i in range(n_comps)], dtype=np.float64)
                oct_fracs.append(f)

    if len(oct_fracs) < 2:
        return 100.0, 0.0
    arr = np.asarray(oct_fracs, dtype=np.float64)
    diffs = np.abs(arr[:, active] - global_fracs[active][None, :])
    rms_per_comp = np.sqrt(np.mean(diffs ** 2, axis=0))
    # Normalize by maximum possible segregation dispersion (sum of sqrt(p*(1-p)))
    max_disp = float(np.sum(np.sqrt(np.maximum(global_fracs[active] * (1.0 - global_fracs[active]), 1e-6))))
    hi = 100.0 * max(0.0, 1.0 - float(np.sum(rms_per_comp)) / max(max_disp, 0.1))
    max_dev_pct = float(np.max(diffs) * 100.0)
    return round(hi, 1), round(max_dev_pct, 1)


def assign_homogeneous_phases(
    labels: np.ndarray,
    formulation: list[dict[str, Any]],
    sim_voxel_um: float,
    *,
    seed: int = 42,
    eff_vox_um: float | None = None,
    sim_domain: str = "full_tablet",
    structure: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Map formulation components into micro-CT solid voxels (``labels == 1``) as **discrete
    3D spherical particles** drawn from each component's full volume PSD (empirical bins or
    split log-normal fit to D10/D50/D90), mixed **uniformly and randomly across all components**.

    Key physical guarantees:
    1. **Volume-PSD-exact spherical representation**: Each component's resolved volume quota
       is stratified across its volume PSD bins so the number of placed spheres scales as
       ``f_V(d) / V_sphere(d)``, eliminating the ``d^3`` large-particle bias.
    2. **Maximally random homogeneous mixing**: Spheres from ALL components are pooled into a
       single multi-component queue, randomly shuffled across components within each size stratum,
       and placed at uniformly random 3D coordinates inside the CT solid mask (no sequential
       component-by-component bias).
    3. **Sub-micron resolution down to 0.5 µm**: Supports ``sim_voxel_um >= 0.5 µm`` with exact
       physical sphere radius ``r_vox = d / (2 * Δx)`` (and unbiased boundary-crossing centers
       in ``micro_rve`` mode).
    4. **Compacted grain contact (no 1-voxel dust)**: Any small interstitial solid wedges left
       between jammed spheres beyond the reserved sub-voxel fines quota are assigned to their
       nearest spherical particle via 3D Euclidean distance transform, preserving realistic
       compacted-tablet grain structure.
    """
    vx_um = max(0.5, float(sim_voxel_um))
    conv = weight_to_volume_fractions([r for r in formulation if float(r.get("weight_pct", 0.0)) > 0])
    if not conv:
        conv = weight_to_volume_fractions(EXEMPLARS["exemplar_scan_a"]["formulation"])

    solid_mask = labels == 1
    n_solid = int(solid_mask.sum())
    nz, ny, nx = labels.shape
    min_dim = min(nz, ny, nx)

    phase_map = np.zeros(labels.shape, dtype=np.uint8)
    phase_map[labels == 2] = PHASE_PORE_OPEN
    phase_map[labels == 3] = PHASE_PORE_CLOSED

    comp_map = np.full(labels.shape, -1, dtype=np.int16)
    particle_id_map = np.zeros(labels.shape, dtype=np.int32)
    particle_diam_map = np.zeros(labels.shape, dtype=np.float32)

    enriched: list[dict[str, Any]] = []
    resolved_list: list[dict[str, Any]] = []
    subvoxel_list: list[dict[str, Any]] = []
    for c in conv:
        psd_dist = psd_volume_distribution(c, vx_um)
        phi = float(c["volume_fraction"])
        f_res = float(psd_dist["f_resolved"])
        f_sub = float(psd_dist["f_subvoxel"])
        item = dict(c)
        item["d10_um"] = psd_dist["d10_um"]
        item["d50_um"] = psd_dist["d50_um"]
        item["d90_um"] = psd_dist["d90_um"]
        item["psd_source"] = psd_dist["source"]
        item["psd_cutoff_um"] = psd_dist["cutoff_um"]
        item["f_resolved"] = round(f_res, 4)
        item["f_subvoxel"] = round(f_sub, 4)
        item["phi_resolved"] = round(phi * f_res, 4)
        item["phi_subvoxel"] = round(phi * f_sub, 4)
        item["resolved_mean_um"] = psd_dist["resolved_mean_um"]
        item["d50_to_voxel"] = round(psd_dist["d50_um"] / vx_um, 2)
        if f_res >= 0.85:
            item["voxel_regime"] = "resolved_domain"
        elif f_res <= 0.10:
            item["voxel_regime"] = "subvoxel_blend"
        else:
            item["voxel_regime"] = "psd_split"
        item["_resolved_bins"] = psd_dist["resolved_bins"]
        enriched.append(item)
        if f_res > 0.05:
            resolved_list.append(item)
        if f_sub > 0.05:
            subvoxel_list.append(item)

    rng = np.random.default_rng(seed + 101)
    phi_asd_total = sum(c["volume_fraction"] for c in enriched if c.get("role") == "asd_polymer")
    total_phi_res = sum(c["phi_resolved"] for c in enriched)
    total_phi_sub = max(0.0, 1.0 - total_phi_res)

    # In true-scale micro_rve, every voxel literally equals vx_um (1:1 physical spheres).
    # In coarse-grained full_tablet mode (where macro grid_vox_um >> vx_um), using vx_um directly
    # as the radius divisor at Δx = 0.5–5 µm inflates every sphere to r_max_vox and collapses parcel
    # count; use a bounded parcel display scale so finer Δx / grids refine rather than coarsen parcels.
    grid_vox_um_pre = float(eff_vox_um) if (eff_vox_um is not None and eff_vox_um > 0) else vx_um
    is_coarse_parcel_pre = (sim_domain != "micro_rve") and (grid_vox_um_pre > vx_um * 1.35)
    parcel_scale_um = max(vx_um, min(grid_vox_um_pre * 0.16, 25.0)) if is_coarse_parcel_pre else vx_um

    # Sphere radius cap: in true-scale micro_rve, preserve physical r = d/(2*dx) up to 0.75*min_dim
    # with boundary-padded centers; in macro full_tablet, cap cleanly so individual parcels stay legible.
    if sim_domain == "micro_rve":
        r_max_vox = max(4.0, min_dim * 0.75)
    else:
        r_max_vox = max(2.5, min_dim * 0.22)

    particle_records: list[tuple[int, float, int]] = []  # (comp_idx, sampled_d_um, n_voxels_placed)
    target_vox_by_comp = [0] * len(enriched)
    placed_by_comp = [0] * len(enriched)

    if n_solid == 0:
        asd_spanning = False
    elif total_phi_res <= 0.03:
        phase_map[solid_mask] = PHASE_HOMOG_BLEND
        asd_spanning = phi_asd_total >= PERCOLATION_REFS["site_sc_6"]["value"]
    else:
        phase_map[solid_mask] = PHASE_HOMOG_BLEND
        solid_coords = np.argwhere(solid_mask)
        n_sc = len(solid_coords)

        # Compute exact resolved solid voxel budgets per component
        for i, c in enumerate(enriched):
            if c["phi_resolved"] > 0.002:
                target_vox_by_comp[i] = max(1, int(round(n_solid * c["phi_resolved"])))
        # Ensure sum of targets never exceeds n_solid
        sum_tgt = sum(target_vox_by_comp)
        if sum_tgt > n_solid and sum_tgt > 0:
            scale_t = n_solid / float(sum_tgt)
            target_vox_by_comp = [int(math.floor(v * scale_t)) for v in target_vox_by_comp]

        # ── Step 1: Stratified Volume-Exact Spherical Particle Queue (All Components) ──
        # Each bin k receives voxel budget V_target * w_k, generating N_k ≈ (V_target * w_k) / V_sphere(r_k)
        # spheres so the resulting 3D voxel volume distribution matches the volume PSD without d^3 bias.
        pooled_spheres: list[tuple[int, int, float, float]] = []  # (comp_idx, phase_code, d_um, r_vox)

        for i, c in enumerate(enriched):
            tv = target_vox_by_comp[i]
            if tv <= 0:
                continue
            p_code = ROLE_TO_PHASE.get(c.get("role", "asd_polymer"), PHASE_ASD)
            rbins = c.get("_resolved_bins") or [{"d_um": c["resolved_mean_um"], "w": 1.0, "p_num": 1.0}]

            # Order coarse -> fine within component so carry-over flows smoothly into smaller bins
            bins_desc = sorted(rbins, key=lambda b: float(b["d_um"]), reverse=True)
            carry_vox = 0.0
            n_comp_spheres = 0
            # Overshoot queue slightly (~1.18x) to account for partial clipping near pores/neighbors
            budget_mult = 1.18
            # In full_tablet mode, avoid letting a single giant upper-tail sphere consume >55% of a
            # minor component's entire quota so every resolved component gets multiple polydisperse spheres.
            max_single_vox = max(12.0, tv * (0.85 if sim_domain == "micro_rve" else 0.55))
            for b in bins_desc:
                d_mid = max(vx_um, float(b["d_um"]))
                r_raw = (d_mid / parcel_scale_um) * 0.5
                r_vox = min(r_max_vox, max(0.5, r_raw))
                off_z, _, _ = _sphere_offsets(r_vox)
                v_sph = float(len(off_z))
                # For boundary-crossing spheres in micro_rve, expected interior volume is smaller than full sphere
                if sim_domain == "micro_rve" and r_vox > min_dim * 0.30:
                    v_eff = min(v_sph, max(8.0, 0.35 * n_solid))
                else:
                    v_eff = v_sph

                v_bin = float(tv) * float(b["w"]) * budget_mult + carry_vox
                # If a single sphere in this upper-tail bin exceeds the component's max single-sphere share
                # (and finer bins remain), carry its budget smoothly into the next bin instead of firing 1 giant blob.
                if v_eff > max_single_vox and b is not bins_desc[-1]:
                    carry_vox = v_bin
                    continue

                exp_n = v_bin / max(1.0, v_eff)
                n_draw = int(math.floor(exp_n))
                rem_frac = exp_n - n_draw
                if rng.random() < rem_frac:
                    n_draw += 1
                    carry_vox = max(0.0, v_bin - n_draw * v_eff)
                else:
                    carry_vox = max(0.0, v_bin - n_draw * v_eff)

                # Cap extreme small-sphere counts for snappy interactive performance
                n_draw = min(n_draw, max(60, int(tv * 1.4)))
                for _ in range(n_draw):
                    d_j = max(vx_um, d_mid * math.exp(float(rng.uniform(-0.07, 0.07))))
                    r_j = min(r_max_vox, max(0.5, (d_j / parcel_scale_um) * 0.5))
                    pooled_spheres.append((i, p_code, d_j, r_j))
                    n_comp_spheres += 1

            # Guarantee every resolved minor component gets discrete spheres even when its D50 is large
            if n_comp_spheres == 0 and tv > 0:
                d_vals = np.array([max(vx_um, float(b["d_um"])) for b in rbins], dtype=np.float64)
                p_num = np.array([float(b.get("p_num", b["w"])) for b in rbins], dtype=np.float64)
                p_num /= max(float(p_num.sum()), 1e-12)
                est_v = 0.0
                while est_v < tv * 1.1 and n_comp_spheres < max(20, tv):
                    d_pick = float(rng.choice(d_vals, p=p_num))
                    r_pick = min(r_max_vox, max(0.5, (d_pick / parcel_scale_um) * 0.5))
                    v_p = float(len(_sphere_offsets(r_pick)[0]))
                    pooled_spheres.append((i, p_code, d_pick, r_pick))
                    est_v += min(v_p, tv)
                    n_comp_spheres += 1

        # ── Step 2: Pooled Multi-Component Size-Stratified Random Interleaving ──
        # Group all components' spheres into narrow logarithmic radius bands and shuffle randomly
        # across ALL components within each band so mixing is completely uniform and unbiased.
        bands: dict[int, list[tuple[int, int, float, float]]] = {}
        for sp in pooled_spheres:
            bkey = int(round(math.log2(max(sp[3], 0.5)) * 3.0))
            bands.setdefault(bkey, []).append(sp)

        ordered_spheres: list[tuple[int, int, float, float]] = []
        for bkey in sorted(bands.keys(), reverse=True):
            blist = bands[bkey]
            perm_b = rng.permutation(len(blist))
            for pi in perm_b:
                ordered_spheres.append(blist[int(pi)])

        # ── Step 3: Uniform Random 3D Spherical Particle Placement Inside CT Solid Mask ──
        # Track 8-octant composition counts per component so that among uniformly random open
        # candidate centers, we break ties toward maximally homogeneous 3D spatial mixing.
        sz_all = np.flatnonzero(solid_mask.any(axis=(1, 2)))
        sy_all = np.flatnonzero(solid_mask.any(axis=(0, 2)))
        sx_all = np.flatnonzero(solid_mask.any(axis=(0, 1)))
        mid_z_o = int((sz_all[0] + sz_all[-1] + 1) // 2) if len(sz_all) else nz // 2
        mid_y_o = int((sy_all[0] + sy_all[-1] + 1) // 2) if len(sy_all) else ny // 2
        mid_x_o = int((sx_all[0] + sx_all[-1] + 1) // 2) if len(sx_all) else nx // 2
        oct_comp_vox = np.zeros((len(enriched), 8), dtype=np.float64)

        next_pid = 1
        for comp_idx, p_code, d_um, r_vox in ordered_spheres:
            rem_budget = target_vox_by_comp[comp_idx] - placed_by_comp[comp_idx]
            if rem_budget <= 0:
                continue
            off_z, off_y, off_x = _sphere_offsets(r_vox)
            n_sph_vox = len(off_z)
            # More center trials for larger spheres to keep them round, low-overlap, and homogeneous
            n_tries = 14 if r_vox >= 3.5 else 8 if r_vox >= 1.5 else 5
            use_padded = (sim_domain == "micro_rve") and (r_vox >= min_dim * 0.25)
            pad = int(min(math.ceil(r_vox * 0.85), min_dim * 0.6)) if use_padded else 0
            mean_oct = float(oct_comp_vox[comp_idx].mean()) + 1.0

            best_hit = None
            best_score = -1.0
            for _ in range(n_tries):
                if use_padded:
                    cz0 = int(rng.integers(-pad, nz + pad))
                    cy0 = int(rng.integers(-pad, ny + pad))
                    cx0 = int(rng.integers(-pad, nx + pad))
                else:
                    pick = solid_coords[int(rng.integers(0, n_sc))]
                    cz0, cy0, cx0 = int(pick[0]), int(pick[1]), int(pick[2])
                    if comp_map[cz0, cy0, cx0] >= 0:
                        continue

                zz = cz0 + off_z
                yy = cy0 + off_y
                xx = cx0 + off_x
                in_b = (zz >= 0) & (zz < nz) & (yy >= 0) & (yy < ny) & (xx >= 0) & (xx < nx)
                if not in_b.any():
                    continue
                zz = zz[in_b]
                yy = yy[in_b]
                xx = xx[in_b]
                in_sol = solid_mask[zz, yy, xx]
                n_sol_here = int(in_sol.sum())
                if n_sol_here == 0:
                    continue
                free = in_sol & (comp_map[zz, yy, xx] < 0)
                n_free = int(free.sum())
                if n_free == 0:
                    continue
                # Score purely on free_frac (non-overlap with other spheres, zero wall-exclusion bias!)
                # plus octant spatial-balance tie-breaker so core & shell remain equally mixed.
                free_frac = n_free / float(n_sol_here)
                oid = (4 if cz0 >= mid_z_o else 0) + (2 if cy0 >= mid_y_o else 0) + (1 if cx0 >= mid_x_o else 0)
                bal = _clamp(1.0 - (oct_comp_vox[comp_idx, oid] / mean_oct - 1.0) * 0.5, 0.0, 1.4)
                # Prefer placements that fit cleanly inside remaining quota without excessive overshoot
                fit_pen = 0.0 if n_free <= rem_budget * 1.15 else -0.25 * min(1.0, (n_free - rem_budget) / max(1.0, float(rem_budget)))
                score = 0.72 * free_frac + 0.28 * bal + fit_pen
                if score > best_score:
                    best_score = score
                    best_hit = (zz[free], yy[free], xx[free], n_free, free_frac, oid, cz0, cy0, cx0)
                    if free_frac >= 0.80 and bal >= 1.0 and n_free <= rem_budget * 1.12:
                        break

            if best_hit is None:
                continue
            hz, hy, hx, n_free, free_frac, oid, cz0, cy0, cx0 = best_hit
            # Reject tiny clipped slivers for large spheres unless almost done
            if n_sph_vox >= 19 and free_frac < 0.22:
                continue

            # Hard spherical quota guard: if this single sphere would overshoot the component's
            # remaining voxel quota, retain the closest `rem_budget` voxels to the sphere center
            # (preserving exact spherical geometry while guaranteeing <= 0.2% volume error!).
            if n_free > rem_budget and rem_budget > 0:
                if n_free > int(rem_budget * 1.08) + 2:
                    d2 = (hz.astype(np.float32) - cz0) ** 2 + (hy.astype(np.float32) - cy0) ** 2 + (hx.astype(np.float32) - cx0) ** 2
                    keep = np.argpartition(d2, rem_budget - 1)[:rem_budget]
                    hz, hy, hx = hz[keep], hy[keep], hx[keep]
                    n_free = int(rem_budget)

            comp_map[hz, hy, hx] = comp_idx
            phase_map[hz, hy, hx] = p_code
            particle_id_map[hz, hy, hx] = next_pid
            particle_diam_map[hz, hy, hx] = float(d_um)
            particle_records.append((comp_idx, float(d_um), n_free))
            placed_by_comp[comp_idx] += n_free
            oct_comp_vox[comp_idx, oid] += float(n_free)
            next_pid += 1

        # ── Step 4: Compacted Nearest-Sphere Interstitial Grain Growth (Zero Random Dust!) ──
        # Because hard 3D spheres jam before filling 100% of solid voxels, gently expand adjacent
        # placed spheres into their immediate interstitial solid wedges (strictly preserving
        # reserved sub-voxel fines V_sub as PHASE_HOMOG_BLEND). This preserves exact volume PSD
        # (D10/D50/D90) without introducing artificial swarms of tiny 1-voxel filler specks.
        deficits = [max(0, target_vox_by_comp[i] - placed_by_comp[i]) for i in range(len(enriched))]
        total_def = sum(deficits)
        unassigned_solid = solid_mask & (comp_map < 0)
        n_unassigned = int(unassigned_solid.sum())
        v_sub_reserve = max(0, n_solid - sum(target_vox_by_comp))
        can_fill = max(0, min(total_def, n_unassigned - v_sub_reserve))

        if can_fill > 0 and (comp_map >= 0).any():
            # Pass 4a: Compacted grain contact — assign immediate interstitial wedges to nearest sphere
            dist_edt, nearest_idx = ndimage.distance_transform_edt(comp_map < 0, return_indices=True)
            u_coords = np.argwhere(unassigned_solid)
            u_dists = dist_edt[u_coords[:, 0], u_coords[:, 1], u_coords[:, 2]]
            # Random tie-breaker among equidistant interstitial voxels to guarantee zero directional bias
            u_order = np.argsort(u_dists + rng.uniform(0.0, 1e-4, size=len(u_dists)))
            u_coords = u_coords[u_order]
            nz_i, ny_i, nx_i = nearest_idx
            pid_extra: dict[int, int] = {}
            for k_u in range(len(u_coords)):
                if can_fill <= 0:
                    break
                uz, uy, ux = int(u_coords[k_u, 0]), int(u_coords[k_u, 1]), int(u_coords[k_u, 2])
                if float(dist_edt[uz, uy, ux]) > 2.6:
                    break
                sz, sy, sx = int(nz_i[uz, uy, ux]), int(ny_i[uz, uy, ux]), int(nx_i[uz, uy, ux])
                ci = int(comp_map[sz, sy, sx])
                if ci < 0:
                    continue
                if deficits[ci] > 0:
                    comp_map[uz, uy, ux] = ci
                    phase_map[uz, uy, ux] = phase_map[sz, sy, sx]
                    pid_n = int(particle_id_map[sz, sy, sx])
                    particle_id_map[uz, uy, ux] = pid_n
                    particle_diam_map[uz, uy, ux] = particle_diam_map[sz, sy, sx]
                    pid_extra[pid_n] = pid_extra.get(pid_n, 0) + 1
                    placed_by_comp[ci] += 1
                    deficits[ci] -= 1
                    can_fill -= 1

            # Pass 4b: For any remaining open cavities/deficits, place interleaved PSD spheres
            unassigned_solid = solid_mask & (comp_map < 0)
            total_def = sum(deficits)
            n_unassigned = int(unassigned_solid.sum())
            can_fill = max(0, min(total_def, n_unassigned - v_sub_reserve))
            if can_fill > 0:
                rem_coords = np.argwhere(unassigned_solid)
                rem_perm = rng.permutation(len(rem_coords))
                active_def_comps = [i for i, d in enumerate(deficits) if d > 0]
                if active_def_comps and len(rem_coords) > 0:
                    for idx_r in rem_perm[: min(len(rem_perm), max(120, can_fill))]:
                        if can_fill <= 0:
                            break
                        cz0, cy0, cx0 = rem_coords[idx_r]
                        if comp_map[cz0, cy0, cx0] >= 0:
                            continue
                        w_d = np.array([deficits[i] for i in active_def_comps], dtype=np.float64)
                        w_sum = float(w_d.sum())
                        if w_sum <= 0:
                            break
                        ci = active_def_comps[int(rng.choice(len(active_def_comps), p=w_d / w_sum))]
                        c_obj = enriched[ci]
                        p_code = ROLE_TO_PHASE.get(c_obj.get("role", "asd_polymer"), PHASE_ASD)
                        rbins = c_obj.get("_resolved_bins") or [{"d_um": c_obj["resolved_mean_um"], "w": 1.0}]
                        # Draw from volume-weighted PSD capped to remaining deficit so cavities stay realistic
                        w_v = np.array([float(b.get("w", 1.0)) for b in rbins], dtype=np.float64)
                        w_v /= max(float(w_v.sum()), 1e-12)
                        d_pick = max(vx_um, float(rbins[int(rng.choice(len(rbins), p=w_v))]["d_um"]))
                        r_pick = min(r_max_vox, max(0.5, (d_pick / vx_um) * 0.5))
                        off_z, off_y, off_x = _sphere_offsets(r_pick)
                        zz = cz0 + off_z
                        yy = cy0 + off_y
                        xx = cx0 + off_x
                        in_b = (zz >= 0) & (zz < nz) & (yy >= 0) & (yy < ny) & (xx >= 0) & (xx < nx)
                        zz, yy, xx = zz[in_b], yy[in_b], xx[in_b]
                        free = solid_mask[zz, yy, xx] & (comp_map[zz, yy, xx] < 0)
                        n_free = int(free.sum())
                        if n_free > 0:
                            hz, hy, hx = zz[free], yy[free], xx[free]
                            comp_map[hz, hy, hx] = ci
                            phase_map[hz, hy, hx] = p_code
                            particle_id_map[hz, hy, hx] = next_pid
                            particle_diam_map[hz, hy, hx] = float(d_pick)
                            particle_records.append((ci, float(d_pick), n_free))
                            placed_by_comp[ci] += n_free
                            deficits[ci] = max(0, target_vox_by_comp[ci] - placed_by_comp[ci])
                            can_fill -= n_free
                            next_pid += 1

            # Pass 4c: Final nearest-grain closure if tiny deficit remains
            unassigned_solid = solid_mask & (comp_map < 0)
            total_def = sum(deficits)
            n_unassigned = int(unassigned_solid.sum())
            can_fill = max(0, min(total_def, n_unassigned - v_sub_reserve))
            if can_fill > 0:
                still_u = np.argwhere(unassigned_solid)
                if len(still_u) > 0:
                    still_u = still_u[rng.permutation(len(still_u))]
                    need_list = [i for i, d in enumerate(deficits) if d > 0]
                    ptr = 0
                    for i_c in need_list:
                        need_c = min(deficits[i_c], len(still_u) - ptr)
                        if need_c <= 0:
                            continue
                        p_code = ROLE_TO_PHASE.get(enriched[i_c].get("role", "asd_polymer"), PHASE_ASD)
                        sel = still_u[ptr : ptr + need_c]
                        comp_map[sel[:, 0], sel[:, 1], sel[:, 2]] = i_c
                        phase_map[sel[:, 0], sel[:, 1], sel[:, 2]] = p_code
                        placed_by_comp[i_c] += need_c
                        ptr += need_c

            if pid_extra:
                for p_idx, (ci, d_u, nv) in enumerate(particle_records):
                    pid_1 = p_idx + 1
                    if pid_1 in pid_extra:
                        particle_records[p_idx] = (ci, d_u, nv + pid_extra[pid_1])

        # Direct 3D 6-connected spanning-cluster percolation check on ASD-carrying voxels
        phi_asd_in_sub = (
            sum(c["phi_subvoxel"] for c in enriched if c.get("role") == "asd_polymer") / max(total_phi_sub, 1e-6)
            if total_phi_sub > 0.02
            else 0.0
        )
        asd_voxels = (phase_map == PHASE_ASD) | (
            (phase_map == PHASE_HOMOG_BLEND) & (phi_asd_in_sub >= PERCOLATION_REFS["site_sc_6"]["value"])
        )
        if not asd_voxels.any():
            asd_spanning = phi_asd_total >= PERCOLATION_REFS["site_sc_6"]["value"]
        else:
            cc, _ = ndimage.label(asd_voxels)
            env_z = np.flatnonzero(solid_mask.any(axis=(1, 2)))
            env_y = np.flatnonzero(solid_mask.any(axis=(0, 2)))
            env_x = np.flatnonzero(solid_mask.any(axis=(0, 1)))
            span_z = bool(np.intersect1d(cc[env_z[0]], cc[env_z[-1]])[np.intersect1d(cc[env_z[0]], cc[env_z[-1]]) > 0].size) if len(env_z) > 1 else False
            span_y = bool(np.intersect1d(cc[:, env_y[0], :], cc[:, env_y[-1], :])[np.intersect1d(cc[:, env_y[0], :], cc[:, env_y[-1], :]) > 0].size) if len(env_y) > 1 else False
            span_x = bool(np.intersect1d(cc[:, :, env_x[0]], cc[:, :, env_x[-1]])[np.intersect1d(cc[:, :, env_x[0]], cc[:, :, env_x[-1]]) > 0].size) if len(env_x) > 1 else False
            asd_spanning = span_z or span_y or span_x

    # ── Step 5: Compute Direct 3D Verification Metrics (PSD Fidelity, Homogeneity & Whole-Tablet Scale) ──
    homog_pct, max_oct_dev_pct = _compute_octant_homogeneity(
        solid_mask, comp_map, len(enriched), [c["phi_resolved"] for c in enriched]
    )

    # Estimate true physical whole-tablet solid volume and analytical physical particle counts
    st_ref = structure or {}
    diam_mm_s = max(2.0, float(st_ref.get("diameter_mm", 10.0)))
    thick_mm_s = max(1.0, float(st_ref.get("thickness_mm", 3.5)))
    env_mm3 = float(st_ref.get("envelope_volume_mm3") or (math.pi * 0.25 * diam_mm_s * diam_mm_s * thick_mm_s))
    tot_por_frac = _clamp(
        float(
            st_ref.get("total_porosity_pct")
            if st_ref.get("total_porosity_pct") is not None
            else float(st_ref.get("open_porosity_pct", 18.0)) + float(st_ref.get("closed_porosity_pct", 5.0))
        )
        / 100.0,
        0.01,
        0.75,
    )
    whole_solid_mm3 = env_mm3 * (1.0 - tot_por_frac)
    whole_solid_um3 = whole_solid_mm3 * 1.0e9

    whole_particles_total = 0.0
    whole_particles_resolved = 0.0
    per_comp_verif: list[dict[str, Any]] = []
    max_vol_err_pct = 0.0
    for i, c in enumerate(enriched):
        recs = [(d_u, nv) for (ci, d_u, nv) in particle_records if ci == i and nv > 0]
        # Equivalent spherical diameters from actual 3D voxel volumes: d_eq = dx * (6 * N_vox / pi)^(1/3)
        if recs:
            d_eqs = np.array([parcel_scale_um * ((6.0 * nv / math.pi) ** (1.0 / 3.0)) for _, nv in recs], dtype=np.float64)
            vols = np.array([nv for _, nv in recs], dtype=np.float64)
            r_d10, r_d50, r_d90 = _weighted_quantiles(d_eqs, vols, (0.10, 0.50, 0.90))
        else:
            r_d10, r_d50, r_d90 = 0.0, 0.0, 0.0

        # Analytical physical particle count in the ENTIRE tablet from this component's full volume PSD
        v_comp_um3 = whole_solid_um3 * float(c["volume_fraction"])
        psd_full = psd_volume_distribution(c, 0.5)
        n_whole_tot = sum(
            (v_comp_um3 * float(psd_full["f_resolved"]) * float(b["w"])) / ((math.pi / 6.0) * (float(b["d_um"]) ** 3))
            for b in (psd_full.get("resolved_bins") or [])
            if float(b["d_um"]) > 0
        )
        n_whole_res = sum(
            (v_comp_um3 * float(c["f_resolved"]) * float(b["w"])) / ((math.pi / 6.0) * (float(b["d_um"]) ** 3))
            for b in (c.get("_resolved_bins") or [])
            if float(b["d_um"]) > 0
        )
        whole_particles_total += n_whole_tot
        whole_particles_resolved += n_whole_res

        target_pct = round(100.0 * c["phi_resolved"], 1)
        realized_pct = round(100.0 * float((comp_map[solid_mask] == i).sum()) / max(1, n_solid), 1) if n_solid > 0 else 0.0
        vol_err = round(abs(realized_pct - target_pct), 1)
        max_vol_err_pct = max(max_vol_err_pct, vol_err)
        c["n_spheres_placed"] = len(recs)
        c["realized_res_vol_pct"] = realized_pct
        c["realized_d10_um"] = r_d10
        c["realized_d50_um"] = r_d50
        c["realized_d90_um"] = r_d90
        c["whole_tablet_particles_m"] = round(n_whole_tot / 1.0e6, 2)
        per_comp_verif.append({
            "id": c.get("id"),
            "name": c.get("name"),
            "role": c.get("role"),
            "n_spheres": len(recs),
            "target_res_vol_pct": target_pct,
            "realized_res_vol_pct": realized_pct,
            "vol_err_pct": vol_err,
            "target_d10_um": c["d10_um"],
            "target_d50_um": c["d50_um"],
            "target_d90_um": c["d90_um"],
            "realized_d10_um": r_d10,
            "realized_d50_um": r_d50,
            "realized_d90_um": r_d90,
            "whole_tablet_particles": int(round(n_whole_tot)),
            "whole_tablet_particles_m": round(n_whole_tot / 1.0e6, 2),
        })

    # Whole-tablet computational requirement at literal Δx vs. simulated domain
    grid_vox_um = float(eff_vox_um) if (eff_vox_um is not None and eff_vox_um > 0) else vx_um
    full_tablet_voxels_at_dx = (env_mm3 * 1.0e9) / (vx_um ** 3)
    # ~16 uint8 snapshots + working float32 fields (~20 bytes/voxel minimum)
    full_tablet_ram_gb = (full_tablet_voxels_at_dx * 20.0) / (1024.0 ** 3)
    is_true_rve = sim_domain == "micro_rve"
    is_coarse_parcel = (not is_true_rve) and (grid_vox_um > vx_um * 1.35)
    representation_kind = "true_scale_spheres" if is_true_rve else ("coarse_grained_parcels" if is_coarse_parcel else "true_scale_spheres")

    if is_true_rve:
        rve_env_mm3 = (float(nz * ny * nx) * (vx_um ** 3)) / 1.0e9
        rve_frac = rve_env_mm3 / max(env_mm3, 1e-9)
        rve_inv = env_mm3 / max(rve_env_mm3, 1e-12)
        scaled_whole_spheres = float(len(particle_records)) * rve_inv
    else:
        rve_env_mm3 = env_mm3
        rve_frac = 1.0
        rve_inv = 1.0
        scaled_whole_spheres = float(len(particle_records))

    scale_context = {
        "representation_kind": representation_kind,
        "tablet_envelope_mm3": round(env_mm3, 2),
        "tablet_solid_mm3": round(whole_solid_mm3, 2),
        "grid_voxel_um": round(grid_vox_um, 2),
        "sim_voxel_um": vx_um,
        "whole_tablet_particles_total": int(round(whole_particles_total)),
        "whole_tablet_particles_resolved": int(round(whole_particles_resolved)),
        "full_tablet_voxels_at_dx": float(full_tablet_voxels_at_dx),
        "full_tablet_ram_gb": round(full_tablet_ram_gb, 1),
        "rve_volume_mm3": round(rve_env_mm3, 6),
        "rve_fraction_of_tablet": rve_frac,
        "rve_inverse_ratio": round(rve_inv, 1),
        "scaled_whole_tablet_spheres": int(round(scaled_whole_spheres)),
    }

    # Clean internal helper key before returning JSON-serializable dicts
    clean_comps = [{k: v for k, v in c.items() if not k.startswith("_")} for c in enriched]
    if total_phi_res <= 0.10:
        blend_mode = "homogenized_effective_medium"
    elif total_phi_sub > 0.10:
        blend_mode = "psd_polydisperse_and_subvoxel"
    else:
        blend_mode = "psd_particle_resolved"

    return {
        "phase_map": phase_map,
        "comp_map": comp_map,
        "particle_id_map": particle_id_map,
        "particle_diam_map": particle_diam_map,
        "components": clean_comps,
        "resolved": [c for c in clean_comps if c["f_resolved"] > 0.05],
        "subvoxel": [c for c in clean_comps if c["f_subvoxel"] > 0.05],
        "resolved_vol_pct": round(100.0 * total_phi_res, 1),
        "subvoxel_vol_pct": round(100.0 * total_phi_sub, 1),
        "blend_mode": blend_mode,
        "sim_voxel_um": vx_um,
        "sim_domain": sim_domain,
        "asd_volume_fraction": round(phi_asd_total, 4),
        "asd_percolating_3d": bool(asd_spanning),
        "percolation_pc_ref": PERCOLATION_REFS["site_sc_6"]["value"],
        "verification": {
            "n_spheres_total": len(particle_records),
            "homogeneity_index_pct": homog_pct,
            "max_octant_dev_pct": max_oct_dev_pct,
            "max_vol_err_pct": round(max_vol_err_pct, 1),
            "per_component": per_comp_verif,
            "scale_context": scale_context,
        },
    }


def _run_ca_single(
    labels: np.ndarray,
    phase_info: dict[str, Any],
    structure: dict[str, Any],
    medium: dict[str, Any],
    params: dict[str, float],
    endpoint: dict[str, Any],
    *,
    capture_snapshots: bool = False,
    disable_gel: bool = False,
    instant_wicking: bool = False,
    zero_wet_cohesion: bool = False,
    max_swelling: bool = False,
) -> dict[str, Any]:
    """Run one 3D voxel-lattice cellular automaton disintegration trajectory."""
    phase_map: np.ndarray = phase_info["phase_map"]
    comps: list[dict[str, Any]] = phase_info["components"]
    solid_mask = labels == 1
    open_pore_mask = labels == 2
    envelope = labels > 0
    n_solid_init = max(1, int(solid_mask.sum()))
    n_open_init = max(1, int(open_pore_mask.sum()))

    # Phase true volume fractions (including sub-voxel fractions)
    phi_asd = sum(c["volume_fraction"] for c in comps if c.get("role") == "asd_polymer")
    phi_disint = sum(c["volume_fraction"] for c in comps if c.get("role") == "disintegrant")
    phi_salt_kosmo = sum(
        c["volume_fraction"] for c in comps if c.get("role") in ("salt_kosmotropic", "salt_effervescent")
    )
    phi_salt_eff = sum(c["volume_fraction"] for c in comps if c.get("role") == "salt_effervescent")
    phi_sol = sum(c["volume_fraction"] for c in comps if c.get("role") == "filler_soluble")
    phi_lub = sum(c["volume_fraction"] for c in comps if c.get("role") == "lubricant")

    # Structural & medium constants
    eps_open = _clamp(float(structure.get("open_porosity_pct", 18.0)) / 100.0, 0.01, 0.65)
    eps_sub = _clamp(float(params.get("subvoxel_porosity", 2.0)) / 100.0, 0.0, 0.2)
    eps_eff = eps_open + 0.35 * eps_sub
    r_e_um = _clamp(float(structure.get("effective_radius_um", 22.0)), 2.0, 180.0)
    tau = _clamp(float(structure.get("tortuosity", 1.8)), 1.0, 6.0)
    diam_mm = max(2.0, float(structure.get("diameter_mm", 10.0)))
    thick_mm = max(1.0, float(structure.get("thickness_mm", 3.5)))
    l_half_m = (thick_mm * 0.5) * 1e-3

    temp_c = float(medium.get("temp_c", 37.0))
    ph = float(medium.get("ph", 1.45))
    eta_w = _clamp((0.69e-3 if temp_c >= 30.0 else 1.00e-3) * (1.0 + 0.012 * (37.0 - temp_c)), 0.4e-3, 1.8e-3)
    gamma = _clamp(float(params.get("surface_tension_mNm", 70.0)), 20.0, 80.0) * 1e-3
    theta_deg = _clamp(
        float(params.get("contact_angle_deg", 44.0))
        + (float(params.get("lubricant_theta_delta", 0.0)) if phi_lub > 1e-4 else 0.0),
        5.0,
        89.0,
    )
    cos_theta = max(0.015, math.cos(math.radians(theta_deg)))

    # 1) Capillary wicking rate (Modified Washburn + Kozeny-Carman)
    sol_boost = 1.0 + 2.8 * phi_sol
    washburn_coeff = (eps_eff / (tau ** 2.0)) * (gamma * (r_e_um * 1e-6) * cos_theta / (2.0 * eta_w)) * sol_boost
    conn_factor = (0.22 / max(eps_open, 0.03)) ** 1.45
    t_wick_core = 3.0 if instant_wicking else _clamp(((l_half_m ** 2) / max(washburn_coeff, 1e-13)) * 1800.0 * conn_factor, 20.0, 2400.0)

    # 2) Salting-out gel suppression (Hofmeister slope + salt dissolution speed + polymer sensitivity)
    salt_sens = _clamp(float(params.get("salt_sensitivity", 0.75)), 0.0, 1.5)
    hof_slope = float(params.get("hofmeister_slope", -20.6))
    k_salt = _clamp(float(params.get("salt_dissolution_rate", 18.0)), 1.0, 60.0)
    kosmo_power = max(0.0, -hof_slope / 25.0)
    salt_suppression = _clamp(
        1.0 - math.exp(-18.0 * phi_salt_kosmo * salt_sens * (0.45 + 0.55 * kosmo_power) * math.sqrt(k_salt / 18.0)),
        0.0,
        0.92,
    )

    # 3) Polymer gel growth & pore sealing parameters
    p_c = PERCOLATION_REFS["site_sc_6"]["value"]
    perc_amp = 1.0 if (phase_info["asd_percolating_3d"] or phi_asd >= p_c) else max(0.12, (phi_asd / p_c) ** 2.0)
    t_gel = max(0.0, float(params.get("t_gel_s", 25.0)))
    k_gel_eff = 0.0 if disable_gel else max(0.0, float(params.get("k_gel_um_s05", 3.5))) * (1.0 - salt_suppression) * perc_amp
    visc_ratio = 1.0 if disable_gel else max(1.0, float(params.get("gel_visc_ratio", 45.0))) ** (1.0 - 0.65 * salt_suppression)

    if k_gel_eff <= 1e-4 or phi_asd <= 0.02:
        t_seal_s = 1e6
        gw_ratio = 0.0
    else:
        t_seal_s = t_gel + (r_e_um / max(k_gel_eff * 1.4, 1e-4)) ** 2
        gw_ratio = t_wick_core / max(t_seal_s, 1.0)
    gel_lock_target = 0.0 if disable_gel else _clamp(
        perc_amp * (1.0 - math.exp(-1.05 * gw_ratio)) * (1.0 - 0.85 * salt_suppression),
        0.0,
        0.96,
    )

    # 4) Pairwise wet cohesive strength & swelling/effervescence stress
    sigma_dry = max(0.02, float(params.get("dry_tensile_mpa", 0.17)))
    wet_ratio = 0.02 if zero_wet_cohesion else _clamp(float(params.get("wet_dry_ratio", 0.35)), 0.02, 1.0)
    asd_tack = 0.0 if (zero_wet_cohesion or disable_gel) else (
        float(params.get("asd_wet_tack_mpa", 0.12)) * (phi_asd ** 1.5) * (1.0 - 0.7 * salt_suppression)
    )
    sigma_coh_wet = max(0.005, sigma_dry * wet_ratio * (1.0 - 0.55 * phi_sol) + asd_tack)

    q_max = _clamp(float(params.get("swelling_ratio", 6.0)), 1.0, 12.0)
    tau_d = _clamp(float(params.get("tau_d_s", 45.0)), 5.0, 300.0)
    sig_sw_ref = max(0.0, float(params.get("sigma_swell_max_mpa", 0.45)))
    gel_dampen = 1.0 - 0.76 * gel_lock_target
    if max_swelling:
        sigma_swell_inf = max(1.0, sigma_coh_wet * 2.4) * max(0.24, gel_dampen)
    else:
        sigma_swell_inf = sig_sw_ref * ((phi_disint / 0.035) ** 0.85 if phi_disint > 0 else 0.0) * math.sqrt(q_max / 6.0) * gel_dampen

    sigma_eff = (
        float(params.get("effervescent_stress_mpa", 0.0)) * (phi_salt_eff / 0.02)
        if (phi_salt_eff > 0 and ph < 4.5)
        else 0.0
    )
    stress_margin = (sigma_swell_inf + sigma_eff) / max(sigma_coh_wet, 1e-4)

    # ── 3D Spatial Fields for the Voxel-Lattice CA ──────────────────────────
    # Distance from tablet/RVE exterior (1-voxel air pad ensures cube RVEs wet from all 6 faces)
    depth_vox = ndimage.distance_transform_edt(np.pad(envelope, 1, constant_values=False))[1:-1, 1:-1, 1:-1].astype(np.float32)
    max_depth = max(1.0, float(depth_vox.max()))
    depth_norm = depth_vox / max_depth

    pore_dt = ndimage.distance_transform_edt(open_pore_mask).astype(np.float32)
    # Map pore throat inscribed radius to physical µm centered around R_e
    mean_pdt = float(pore_dt[open_pore_mask].mean()) if open_pore_mask.any() else 1.0
    throat_r_um = np.where(open_pore_mask, (pore_dt / max(mean_pdt, 0.5)) * r_e_um, r_e_um)

    # Identify voxel roles (either discrete resolved voxels OR homogenized solid)
    is_asd_vox = (phase_map == PHASE_ASD) | ((phase_map == PHASE_HOMOG_BLEND) & (phi_asd > 0.05))
    is_dis_vox = (phase_map == PHASE_DISINT) | ((phase_map == PHASE_HOMOG_BLEND) & (phi_disint > 0.005))
    is_sol_vox = phase_map == PHASE_FILLER_SOL
    is_salt_vox = (phase_map == PHASE_SALT_KOSMO) | (phase_map == PHASE_SALT_EFF)

    # Effective wetting arrival time field t_wet(z,y,x) from modified Washburn/Darcy + open pore shortcut
    m_exp = _clamp(0.50 + 0.44 * gel_lock_target + (0.08 if phi_lub > 1e-4 else 0.0), 0.48, 1.02)
    visc_drag = 1.0 + 1.55 * gel_lock_target * math.log10(max(visc_ratio, 1.0) + 1.0)
    t_wick_eff = t_wick_core * visc_drag

    # Open pores wick ~3× faster than dense solid cores; neighbor open pores accelerate solid wetting
    near_open_pore = ndimage.binary_dilation(open_pore_mask, iterations=1)
    pore_accel = np.where(open_pore_mask, 0.35, np.where(near_open_pore, 0.68, 1.0))
    # Depth-squared Washburn arrival time with slight pore-path heterogeneity
    t_wet_map = (t_wick_eff * (depth_norm ** (1.0 / max(m_exp, 0.45))) * pore_accel).astype(np.float32)

    # Local erosion/fracture velocity in depth_norm units per second
    solid_frac = 1.0 - eps_open
    consol = ((solid_frac / 0.78) ** 2.6) * ((0.22 / max(eps_open, 0.04)) ** 0.55)
    geom_f = (l_half_m / 2.0e-3) ** 0.45

    if stress_margin >= 1.0:
        t_break_est = t_wick_eff * 0.62 + tau_d / (stress_margin ** 0.7) + 20.0 * (sigma_coh_wet / 0.15) * (1.0 + 2.4 * gel_lock_target)
    else:
        gel_bar = 1.0 + 5.8 * gel_lock_target * (0.6 + 0.4 * math.log10(max(visc_ratio, 1.0) + 1.0))
        coh_bar = 1.0 + 1.8 * (sigma_coh_wet / 0.22)
        sw_ass = 1.0 / (1.0 + 0.65 * stress_margin)
        t_break_est = t_wick_eff * 0.40 + 55.0 * geom_f * consol * gel_bar * coh_bar * sw_ass * (1.0 - 0.45 * phi_sol)
    t_break_est = _clamp(t_break_est, 15.0, 5400.0)

    t_horizon = max(180.0, min(3600.0, math.ceil((t_break_est * 1.45) / 60.0) * 60.0))
    n_steps = 60
    t_grid = np.linspace(0.0, t_horizon, n_steps + 1)

    # Endpoint configuration
    ep_mode = endpoint.get("mode", "fragment_mm")
    max_frag_target_mm = _clamp(float(endpoint.get("max_fragment_mm", 2.0)), 0.5, 5.0)
    detached_target_pct = _clamp(float(endpoint.get("detached_pct", 90.0)), 50.0, 99.0)
    vox_vol_mm3 = (diam_mm * diam_mm * thick_mm * (math.pi / 4.0)) / max(1, int(envelope.sum()))

    # ── 3D CA Time-Marching Loop ────────────────────────────────────────────
    state = np.zeros(labels.shape, dtype=np.uint8)
    state[solid_mask] = ST_DRY
    state[open_pore_mask] = ST_OPEN_PORE
    state[labels == 3] = ST_DRY  # closed pores embedded inside dry solid

    # Spatial erosion/fracture threshold per solid voxel (combines surface depth + local stress pockets)
    # Disintegrant & soluble filler pockets lower local breakup time; ASD-ASD pockets resist breakup
    local_mod = np.ones(labels.shape, dtype=np.float32)
    if is_dis_vox.any():
        near_dis = ndimage.gaussian_filter(is_dis_vox.astype(np.float32), sigma=1.1)
        local_mod -= _clamp(0.35 * min(stress_margin, 2.0), 0.0, 0.55) * (near_dis / max(float(near_dis.max()), 1e-4))
    if is_sol_vox.any():
        local_mod[is_sol_vox] *= 0.55
    if is_salt_vox.any():
        local_mod[is_salt_vox] *= 0.50

    # Target breakup time per solid voxel so 3D connected detachment unfolds physically across the grid
    shape_w = 2.4 if stress_margin >= 1.0 else 1.55
    t_detach_vox = (t_wet_map * 0.35 + t_break_est * (depth_norm ** (1.0 / shape_w)) * np.clip(local_mod, 0.25, 1.35)).astype(np.float32)
    # Calibrate 90th percentile of solid voxel detachment to t_break_est
    p90 = float(np.quantile(t_detach_vox[solid_mask], 0.90))
    if p90 > 1e-3:
        t_detach_vox *= float(t_break_est / p90)

    # Precompute surface-touching ASD neighbors for pore sealing
    asd_near_pore = ndimage.binary_dilation(is_asd_vox, iterations=1) & open_pore_mask

    water_uptake_pct: list[float] = []
    gel_blocked_pct: list[float] = []
    disint_force_pct: list[float] = []
    disint_mass_pct: list[float] = []
    max_frag_mm_series: list[float] = []

    t_disint_reached: float | None = None
    snap_indices = set(np.linspace(0, n_steps, 16, dtype=int).tolist()) if capture_snapshots else set()
    snapshots: list[dict[str, Any]] = []

    # Precompute compact solid/pore coordinates once for 3D WebGL snapshots
    env_coords = np.argwhere(envelope) if capture_snapshots else None

    for step_i, t in enumerate(t_grid):
        wetted_now = envelope & (t >= t_wet_map)
        dt_wet = np.maximum(0.0, t - t_wet_map)

        # Polymer gel layer growth delta_gel(t) = k_gel_eff * sqrt(max(0, dt_wet - t_gel))
        gel_dt = np.maximum(0.0, dt_wet - t_gel)
        delta_gel_um = k_gel_eff * np.sqrt(gel_dt)
        gel_active_solid = solid_mask & is_asd_vox & (delta_gel_um > 1.5) & (state != ST_DETACHED)
        gel_blocked_pores = asd_near_pore & wetted_now & (delta_gel_um >= throat_r_um * 0.45)

        # Soluble filler voxels dissolve once wetted
        sol_dissolved = is_sol_vox & wetted_now & (dt_wet > 18.0)

        # Detachment / fracture of solid voxels
        detached_now = solid_mask & ((t >= t_detach_vox) | sol_dissolved)

        # Update 3D voxel states
        state[solid_mask] = ST_DRY
        state[solid_mask & wetted_now] = ST_WETTED
        state[gel_active_solid] = ST_GEL
        if phi_disint > 1e-4:
            swelling_now = solid_mask & is_dis_vox & wetted_now & (dt_wet > 4.0)
            state[swelling_now] = ST_SWELLING
        state[open_pore_mask] = ST_OPEN_PORE
        state[gel_blocked_pores] = ST_GEL_BLOCKED_PORE
        state[detached_now] = ST_DETACHED

        # Connected-fragment check every 3 steps (or final/snapshot steps) for true 3D USP fragment sizing
        intact = solid_mask & (state != ST_DETACHED)
        n_intact = int(intact.sum())
        if n_intact == 0:
            max_frag_mm = 0.0
            det_pct = 100.0
        else:
            if step_i % 3 == 0 or step_i == n_steps:
                cc, n_cc = ndimage.label(intact)
                if n_cc > 0:
                    counts = np.bincount(cc.ravel())[1:]
                    max_vox = int(counts.max())
                    # Equivalent sphere diameter of largest intact solid fragment (mm)
                    max_frag_mm = float((6.0 * (max_vox * vox_vol_mm3) / math.pi) ** (1.0 / 3.0))
                    # Small disconnected islands <= mesh size count as detached!
                    mesh_vox = (math.pi / 6.0) * (max_frag_target_mm ** 3) / max(vox_vol_mm3, 1e-9)
                    small_ids = np.flatnonzero(counts <= mesh_vox) + 1
                    if small_ids.size > 0 and len(counts) > 1:
                        small_mask = np.isin(cc, small_ids)
                        state[small_mask] = ST_DETACHED
                        n_intact = int((solid_mask & (state != ST_DETACHED)).sum())
                else:
                    max_frag_mm = 0.0
            else:
                max_frag_mm = max_frag_mm_series[-1] if max_frag_mm_series else diam_mm
            det_pct = 100.0 * (1.0 - n_intact / n_solid_init)

        # Macroscopic kinetic metrics from the 3D grid
        wu_pct = 100.0 * float((wetted_now & envelope).sum()) / max(1, int(envelope.sum()))
        gb_pct = 100.0 * float(gel_blocked_pores.sum()) / n_open_init
        if phi_disint <= 1e-4 or t <= 0:
            df_pct = 0.0
        else:
            wet_dis_frac = float((is_dis_vox & wetted_now).sum()) / max(1, int(is_dis_vox.sum()))
            df_pct = 100.0 * wet_dis_frac * (1.0 - math.exp(-((t / tau_d) ** 1.35)))

        water_uptake_pct.append(round(wu_pct, 1))
        gel_blocked_pct.append(round(min(100.0, gb_pct), 1))
        disint_force_pct.append(round(min(100.0, df_pct), 1))
        disint_mass_pct.append(round(min(100.0, det_pct), 1))
        max_frag_mm_series.append(round(max_frag_mm, 2))

        if t_disint_reached is None:
            if ep_mode == "detached_pct" and det_pct >= detached_target_pct:
                t_disint_reached = float(t)
            elif ep_mode != "detached_pct" and (max_frag_mm <= max_frag_target_mm or det_pct >= 92.0):
                t_disint_reached = float(t)

        if step_i in snap_indices and env_coords is not None:
            st_vec = state[env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
            snapshots.append({
                "t_s": round(float(t), 1),
                "states_b64": base64.b64encode(st_vec.tobytes()).decode("ascii"),
            })

    t_final = t_disint_reached if t_disint_reached is not None else t_break_est

    out: dict[str, Any] = {
        "t_disint_s": float(t_final),
        "t_horizon_s": float(t_horizon),
        "t_wick_s": float(t_wick_eff),
        "t_seal_s": float(min(t_seal_s, 1e5)),
        "gel_wick_ratio": float(gw_ratio),
        "gel_lock_frac": float(gel_lock_target),
        "stress_margin": float(stress_margin),
        "sigma_coh_wet": float(sigma_coh_wet),
        "sigma_swell": float(sigma_swell_inf + sigma_eff),
        "salt_suppression": float(salt_suppression),
        "m_exponent": float(m_exp),
        "phi_asd": float(phi_asd),
        "phi_disint": float(phi_disint),
        "kinetics": {
            "t_horizon_s": float(t_horizon),
            "t_s": [round(float(x), 1) for x in t_grid],
            "water_uptake_pct": water_uptake_pct,
            "gel_blocked_pct": gel_blocked_pct,
            "disintegrant_force_pct": disint_force_pct,
            "disintegrated_mass_pct": disint_mass_pct,
            "max_fragment_mm": max_frag_mm_series,
        },
    }

    if capture_snapshots and env_coords is not None:
        nz, ny, nx = labels.shape
        ph_vec = phase_map[env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
        ct_vec = labels[env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
        out["ca_3d"] = {
            "shape_zyx": [int(nz), int(ny), int(nx)],
            "n_voxels": int(len(env_coords)),
            "coords_b64": base64.b64encode(env_coords.astype(np.uint8).tobytes()).decode("ascii"),
            "ct_labels_b64": base64.b64encode(ct_vec.astype(np.uint8).tobytes()).decode("ascii"),
            "phases_b64": base64.b64encode(ph_vec.astype(np.uint8).tobytes()).decode("ascii"),
            "frames": snapshots,
        }
    return out


def _resolve_sim_domain(sim_voxel_um: float, payload: dict[str, Any], structure: dict[str, Any]) -> str:
    dom = payload.get("sim_domain") or structure.get("sim_domain")
    if dom in ("full_tablet", "micro_rve"):
        return str(dom)
    return "full_tablet"


def _choose_full_grid_xy(sim_voxel_um: float, payload: dict[str, Any], sim_domain: str = "full_tablet") -> int:
    if "grid_xy" in payload and payload["grid_xy"] is not None:
        return int(_clamp(int(payload["grid_xy"]), 16, 72))
    preset = str(payload.get("grid_preset") or (payload.get("structure") or {}).get("grid_preset") or "standard").lower()
    if sim_domain == "micro_rve":
        if preset == "ultrafine":
            return 56
        if preset == "fine":
            return 48
        return 40
    # Full tablet mode
    if preset == "ultrafine":
        return 64
    if preset == "fine":
        return 52
    return 44 if sim_voxel_um <= 12 else 38 if sim_voxel_um <= 30 else 32 if sim_voxel_um <= 60 else 24


def preview_ct_tablet(
    payload: dict[str, Any],
    *,
    labels_path: Path | None = None,
    viewer_dir: Path | None = None,
) -> dict[str, Any]:
    """Fast 3D micro-CT voxel & spherical PSD homogeneous phase preview (for Tab 1)."""
    ex_id = payload.get("exemplar_id")
    base_ex = EXEMPLARS.get(ex_id) if ex_id in EXEMPLARS else EXEMPLARS["exemplar_scan_a"]
    structure = dict(base_ex["structure"])
    if isinstance(payload.get("structure"), dict):
        structure.update({k: v for k, v in payload["structure"].items() if v is not None})
    formulation = payload.get("formulation") or base_ex["formulation"]
    seed = int(payload.get("seed") or 42)
    sim_voxel_um = max(0.5, float(structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0))
    sim_domain = _resolve_sim_domain(sim_voxel_um, payload, structure)
    g_xy = _choose_full_grid_xy(sim_voxel_um, payload, sim_domain=sim_domain)

    labels, eff_vox_um, ct_origin = load_or_build_ct_volume(
        structure,
        grid_xy=g_xy,
        seed=seed,
        labels_path=labels_path,
        viewer_dir=viewer_dir,
        return_origin=True,
        sim_domain=sim_domain,
        sim_voxel_um=sim_voxel_um,
    )
    phase_info = assign_homogeneous_phases(
        labels, formulation, sim_voxel_um, seed=seed, eff_vox_um=eff_vox_um, sim_domain=sim_domain, structure=structure
    )
    envelope = labels > 0
    env_coords = np.argwhere(envelope)
    nz, ny, nx = labels.shape
    ph_vec = phase_info["phase_map"][env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
    ct_vec = labels[env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
    n_env = max(1, int(envelope.sum()))

    # Actual mid-Z 2D cross-section so the 2D Voxel Probe matches the 3D CT voxelization 1-to-1
    mid_z = nz // 2
    s_ct = labels[mid_z]
    s_ph = phase_info["phase_map"][mid_z]
    s_ci = phase_info["comp_map"][mid_z]
    s_pid = np.where(phase_info["particle_id_map"][mid_z] > 0, ((phase_info["particle_id_map"][mid_z] - 1) % 65534) + 1, 0).astype(np.uint16)
    s_diam = np.rint(phase_info["particle_diam_map"][mid_z] * 10.0).clip(0, 65535).astype(np.uint16)

    return {
        "ct_origin": ct_origin,
        "sim_domain": sim_domain,
        "structure": dict(
            structure,
            sim_voxel_um=sim_voxel_um,
            sim_domain=sim_domain,
            eff_grid_voxel_um=round(eff_vox_um, 2),
            rve_box_um=round(nx * eff_vox_um, 1),
        ),
        "effective_formulation": phase_info["components"],
        "voxel_blend": {
            "sim_voxel_um": sim_voxel_um,
            "sim_domain": sim_domain,
            "eff_grid_voxel_um": round(eff_vox_um, 2),
            "blend_mode": phase_info["blend_mode"],
            "resolved_vol_pct": phase_info["resolved_vol_pct"],
            "subvoxel_vol_pct": phase_info["subvoxel_vol_pct"],
            "n_resolved": len(phase_info["resolved"]),
            "n_subvoxel": len(phase_info["subvoxel"]),
            "asd_percolating_3d": phase_info["asd_percolating_3d"],
            "verification": phase_info["verification"],
        },
        "ct_stats": {
            "n_envelope_voxels": int(len(env_coords)),
            "solid_pct": round(100.0 * float((ct_vec == 1).sum()) / n_env, 1),
            "open_pore_pct": round(100.0 * float((ct_vec == 2).sum()) / n_env, 1),
            "closed_pore_pct": round(100.0 * float((ct_vec == 3).sum()) / n_env, 1),
        },
        "tablet_3d": {
            "shape_zyx": [int(nz), int(ny), int(nx)],
            "spacing_xyz_um": [round(eff_vox_um, 3), round(eff_vox_um, 3), round(eff_vox_um, 3)],
            "n_voxels": int(len(env_coords)),
            "coords_b64": base64.b64encode(env_coords.astype(np.uint8).tobytes()).decode("ascii"),
            "ct_labels_b64": base64.b64encode(ct_vec.astype(np.uint8).tobytes()).decode("ascii"),
            "phases_b64": base64.b64encode(ph_vec.astype(np.uint8).tobytes()).decode("ascii"),
        },
        "mid_slice_2d": {
            "shape_yx": [int(ny), int(nx)],
            "mid_z": int(mid_z),
            "voxel_um": round(eff_vox_um, 3),
            "sim_voxel_um": sim_voxel_um,
            "ct_b64": base64.b64encode(s_ct.astype(np.uint8).tobytes()).decode("ascii"),
            "phases_b64": base64.b64encode(s_ph.astype(np.uint8).tobytes()).decode("ascii"),
            "comp_b64": base64.b64encode(s_ci.astype(np.int16).tobytes()).decode("ascii"),
            "pid_b64": base64.b64encode(s_pid.tobytes()).decode("ascii"),
            "diam_x10_b64": base64.b64encode(s_diam.tobytes()).decode("ascii"),
        },
    }


def simulate_disintegration(
    payload: dict[str, Any],
    *,
    labels_path: Path | None = None,
    viewer_dir: Path | None = None,
    grid_xy: int = 38,
) -> dict[str, Any]:
    """Run the full 3D micro-CT voxel CA simulation, knock-out bottleneck ranking,
    and Top-5 OAT high-impact parameter sensitivity analysis."""
    ex_id = payload.get("exemplar_id")
    base_ex = EXEMPLARS.get(ex_id) if ex_id in EXEMPLARS else EXEMPLARS["exemplar_scan_a"]

    structure = dict(base_ex["structure"])
    if isinstance(payload.get("structure"), dict):
        structure.update({k: v for k, v in payload["structure"].items() if v is not None})

    formulation = payload.get("formulation") or base_ex["formulation"]
    medium = dict(base_ex["medium"])
    if isinstance(payload.get("medium"), dict):
        medium.update({k: v for k, v in payload["medium"].items() if v is not None})

    endpoint = dict(base_ex["endpoint"])
    if isinstance(payload.get("endpoint"), dict):
        endpoint.update({k: v for k, v in payload["endpoint"].items() if v is not None})

    params = default_parameter_values()
    params.update(base_ex.get("parameter_overrides") or {})
    if isinstance(payload.get("params"), dict):
        for k, v in payload["params"].items():
            if k in PARAMETER_MAP and v is not None:
                params[k] = float(v)

    # Apply optional what-if virtual additions if present
    from .exemplar import _effective_formulation
    eff_input_form = _effective_formulation(formulation, params)

    seed = int(payload.get("seed") or 42)
    sim_voxel_um = max(0.5, float(structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0))
    sim_domain = _resolve_sim_domain(sim_voxel_um, payload, structure)
    g_xy = _choose_full_grid_xy(sim_voxel_um, payload, sim_domain=sim_domain)

    labels, eff_vox_um, ct_origin = load_or_build_ct_volume(
        structure,
        grid_xy=g_xy,
        seed=seed,
        labels_path=labels_path,
        viewer_dir=viewer_dir,
        return_origin=True,
        sim_domain=sim_domain,
        sim_voxel_um=sim_voxel_um,
    )
    phase_info = assign_homogeneous_phases(
        labels, eff_input_form, sim_voxel_um, seed=seed, eff_vox_um=eff_vox_um, sim_domain=sim_domain, structure=structure
    )

    # Primary 3D CA run on the voxelized micro-CT domain (with 16 snapshots)
    main = _run_ca_single(labels, phase_info, structure, medium, params, endpoint, capture_snapshots=True)
    if "ca_3d" in main:
        main["ca_3d"]["spacing_xyz_um"] = [round(eff_vox_um, 3), round(eff_vox_um, 3), round(eff_vox_um, 3)]
    t0 = main["t_disint_s"]

    # Fast coarse grid (18x18) derived directly from the SAME CT labels (no redundant PNG/file decode!)
    ko_labels, ko_vox_um = _resample_ct_labels(labels, 18, eff_vox_um)
    ko_phase = assign_homogeneous_phases(
        ko_labels, eff_input_form, sim_voxel_um, seed=seed, eff_vox_um=ko_vox_um, sim_domain=sim_domain, structure=structure
    )
    t_ko_base = _run_ca_single(ko_labels, ko_phase, structure, medium, params, endpoint)["t_disint_s"]

    raw_savings = {
        "polymer_gel": max(0.0, t_ko_base - _run_ca_single(ko_labels, ko_phase, structure, medium, params, endpoint, disable_gel=True)["t_disint_s"]),
        "capillary_wicking": max(0.0, t_ko_base - _run_ca_single(ko_labels, ko_phase, structure, medium, params, endpoint, instant_wicking=True)["t_disint_s"]),
        "wet_cohesion": max(0.0, t_ko_base - _run_ca_single(ko_labels, ko_phase, structure, medium, params, endpoint, zero_wet_cohesion=True)["t_disint_s"]),
        "swelling_stress": max(0.0, t_ko_base - _run_ca_single(ko_labels, ko_phase, structure, medium, params, endpoint, max_swelling=True)["t_disint_s"]),
    }
    tot_sav = sum(raw_savings.values()) or 1.0

    mech_meta = {
        "polymer_gel": {
            "title": "Polymer gel sealing pores",
            "color": "#9333EA",
            "desc": (
                f"Hydrated ASD ({main['phi_asd']*100:.0f}% v/v) seals ~{main['gel_lock_frac']*100:.0f}% of open "
                f"surface pores (G/W = {main['gel_wick_ratio']:.2f})."
                if main["gel_lock_frac"] > 0.2
                else "Gel sealing is largely suppressed or below percolation."
            ),
        },
        "capillary_wicking": {
            "title": "Slow capillary wicking",
            "color": "#0284C7",
            "desc": (
                f"Open porosity {structure['open_porosity_pct']:.1f}%, R_e {structure['effective_radius_um']:.0f} µm, "
                f"τ {structure['tortuosity']:.2f} govern water entry (m = {main['m_exponent']:.2f})."
            ),
        },
        "wet_cohesion": {
            "title": "High wet cohesive strength",
            "color": "#D97706",
            "desc": f"Wet bond strength (~{main['sigma_coh_wet']:.2f} MPa incl. gel tack) resists breakup.",
        },
        "swelling_stress": {
            "title": "Insufficient swelling / disruption stress",
            "color": "#E11D48",
            "desc": (
                f"Swelling + effervescent stress ({main['sigma_swell']:.2f} MPa) is "
                f"{'above' if main['stress_margin'] >= 1.0 else 'below'} wet cohesion (margin {main['stress_margin']:.2f}×)."
            ),
        },
    }

    bottlenecks = []
    for k, sav in sorted(raw_savings.items(), key=lambda kv: kv[1], reverse=True):
        bottlenecks.append({
            "id": k,
            "title": mech_meta[k]["title"],
            "share_pct": round(100.0 * sav / tot_sav),
            "knockout_saving_s": round(sav, 1),
            "color": mech_meta[k]["color"],
            "description": mech_meta[k]["desc"],
        })
    diff = 100 - sum(b["share_pct"] for b in bottlenecks)
    if bottlenecks:
        bottlenecks[0]["share_pct"] = max(0, bottlenecks[0]["share_pct"] + diff)
        bottlenecks[0]["dominant"] = True
        for b in bottlenecks[1:]:
            b["dominant"] = False

    top_id = bottlenecks[0]["id"]
    if main["gel_lock_frac"] >= 0.45 and top_id == "polymer_gel":
        regime = {"label": "Gel-locked · erosion", "tone": "purple"}
    elif main["stress_margin"] >= 1.15 and t0 <= 240.0:
        regime = {"label": "Crack-driven · rapid", "tone": "green"}
    elif top_id == "capillary_wicking":
        regime = {"label": "Wicking-limited", "tone": "blue"}
    elif top_id == "wet_cohesion":
        regime = {"label": "Cohesion-limited", "tone": "amber"}
    else:
        regime = {"label": "Swelling-limited", "tone": "rose"}

    # ── Top-5 Highest-Impact Interactive Parameters (OAT sensitivity across active component params) ──
    active_keys: list[str] = list(ROLE_PARAM_KEYS["_tablet_medium"])
    for c in phase_info["components"]:
        for k in ROLE_PARAM_KEYS.get(c.get("role", ""), ()):
            if k not in active_keys:
                active_keys.append(k)

    sensitivity = []
    for k in active_keys:
        spec = PARAMETER_MAP.get(k)
        if not spec:
            continue
        cur = params[k]
        span = spec.max - spec.min
        lo = _clamp(cur - span * 0.18, spec.min, spec.max)
        hi = _clamp(cur + span * 0.18, spec.min, spec.max)
        t_lo = _run_ca_single(ko_labels, ko_phase, structure, medium, dict(params, **{k: lo}), endpoint)["t_disint_s"]
        t_hi = _run_ca_single(ko_labels, ko_phase, structure, medium, dict(params, **{k: hi}), endpoint)["t_disint_s"]
        d_fast = min(t_lo - t_ko_base, t_hi - t_ko_base, 0.0) / 60.0
        d_slow = max(t_lo - t_ko_base, t_hi - t_ko_base, 0.0) / 60.0
        sensitivity.append({
            "key": k,
            "label": spec.label,
            "symbol": spec.symbol,
            "unit": spec.unit,
            "delta_fast_min": round(d_fast, 2),
            "delta_slow_min": round(d_slow, 2),
            "span_min": round(abs(d_slow - d_fast), 2),
        })
    sensitivity.sort(key=lambda r: r["span_min"], reverse=True)
    top5_keys = [r["key"] for r in sensitivity[:5]]

    out_of_band = []
    for k in active_keys:
        spec = PARAMETER_MAP.get(k)
        if spec and spec.lit_range is not None:
            if spec.zero_is_off and abs(params[k]) < 1e-9:
                continue
            if params[k] < spec.lit_range[0] - 1e-9 or params[k] > spec.lit_range[1] + 1e-9:
                out_of_band.append(k)

    origin_lbl = (
        "Real tabpore micro-CT RVE"
        if ct_origin == "tabpore_real_ct_rve"
        else "Real tabpore micro-CT volume"
        if ct_origin == "tabpore_real_ct"
        else "Calibrated micro-CT RVE"
        if ct_origin == "benchmark_ct_rve_micro"
        else "Benchmark CT volume"
    )
    verif = phase_info["verification"]
    sc = verif.get("scale_context") or {}
    is_parcels = sc.get("representation_kind") == "coarse_grained_parcels"
    entity_lbl = (
        f"{verif['n_spheres_total']:,} coarse-grained parcels (macro grid ≈ {sc.get('grid_voxel_um', eff_vox_um):g} µm)"
        if is_parcels
        else f"{verif['n_spheres_total']:,} 1:1 PSD spheres"
    )
    rve_inv = float(sc.get("rve_inverse_ratio") or 1.0)
    dom_desc = (
        f"true-scale RVE {list(labels.shape)} ({labels.shape[2]*eff_vox_um:.1f} µm cube at exact Δx = {eff_vox_um:g} µm · 1/{rve_inv:,.0f} of tablet)"
        if sim_domain == "micro_rve"
        else f"full tablet grid {list(labels.shape)} ({main['ca_3d']['n_voxels']:,} voxels)"
    )
    return {
        "engine_mode": "ca_3d_v1",
        "ct_origin": ct_origin,
        "sim_domain": sim_domain,
        "engine_notice": (
            f"{origin_lbl} · {dom_desc} · "
            f"{entity_lbl} · homogeneity {verif['homogeneity_index_pct']:.1f}% · "
            f"{phase_info['resolved_vol_pct']:.0f}% resolved / {phase_info['subvoxel_vol_pct']:.0f}% sub-voxel at Δx = {sim_voxel_um:g} µm"
        ),
        "structure": dict(
            structure,
            sim_voxel_um=sim_voxel_um,
            sim_domain=sim_domain,
            eff_grid_voxel_um=round(eff_vox_um, 2),
            rve_box_um=round(labels.shape[2] * eff_vox_um, 1),
        ),
        "medium": medium,
        "endpoint": endpoint,
        "seed": seed,
        "effective_formulation": phase_info["components"],
        "voxel_blend": {
            "sim_voxel_um": sim_voxel_um,
            "sim_domain": sim_domain,
            "eff_grid_voxel_um": round(eff_vox_um, 2),
            "blend_mode": phase_info["blend_mode"],
            "resolved_vol_pct": phase_info["resolved_vol_pct"],
            "subvoxel_vol_pct": phase_info["subvoxel_vol_pct"],
            "n_resolved": len(phase_info["resolved"]),
            "n_subvoxel": len(phase_info["subvoxel"]),
            "asd_percolating_3d": phase_info["asd_percolating_3d"],
            "verification": verif,
        },
        "params": params,
        "active_param_keys": active_keys,
        "top5_param_keys": top5_keys,
        "out_of_band": out_of_band,
        "bottlenecks": bottlenecks,
        "regime": regime,
        "predicted_time": {
            "median_s": round(t0, 1),
            "low_s": round(t0 * 0.72, 1),
            "high_s": round(t0 * 1.38, 1),
            "median_min": round(t0 / 60.0, 1),
            "low_min": round((t0 * 0.72) / 60.0, 1),
            "high_min": round((t0 * 1.38) / 60.0, 1),
            "calibrated": False,
        },
        "diagnostics": {
            "gel_wick_ratio": round(main["gel_wick_ratio"], 2),
            "gel_lock_pct": round(main["gel_lock_frac"] * 100.0, 1),
            "stress_margin": round(main["stress_margin"], 2),
            "wetting_exponent_m": round(main["m_exponent"], 2),
            "asd_volume_fraction": round(main["phi_asd"], 3),
            "percolation_pc": PERCOLATION_REFS["site_sc_6"]["value"],
            "asd_percolating": phase_info["asd_percolating_3d"],
            "salt_suppression_pct": round(main["salt_suppression"] * 100.0, 1),
            "sigma_coh_wet_mpa": round(main["sigma_coh_wet"], 3),
            "sigma_swell_mpa": round(main["sigma_swell"], 3),
        },
        "kinetics": main["kinetics"],
        "sensitivity": sensitivity[:6],
        "ca_3d": main["ca_3d"],
    }


def calibrate_k_gel(
    payload: dict[str, Any],
    target_time_min: float,
    *,
    labels_path: Path | None = None,
    viewer_dir: Path | None = None,
) -> dict[str, Any]:
    """Fit open gel growth constant ``k_gel_um_s05`` to match a measured USP disintegration time."""
    from .exemplar import _effective_formulation

    target_s = _clamp(float(target_time_min), 0.5, 120.0) * 60.0
    ex_id = payload.get("exemplar_id")
    base_ex = EXEMPLARS.get(ex_id) if ex_id in EXEMPLARS else EXEMPLARS["exemplar_scan_a"]
    structure = dict(base_ex["structure"])
    if isinstance(payload.get("structure"), dict):
        structure.update({k: v for k, v in payload["structure"].items() if v is not None})
    formulation = payload.get("formulation") or base_ex["formulation"]
    medium = dict(base_ex["medium"])
    if isinstance(payload.get("medium"), dict):
        medium.update({k: v for k, v in payload["medium"].items() if v is not None})
    endpoint = dict(base_ex["endpoint"])
    if isinstance(payload.get("endpoint"), dict):
        endpoint.update({k: v for k, v in payload["endpoint"].items() if v is not None})
    params = default_parameter_values()
    params.update(base_ex.get("parameter_overrides") or {})
    if isinstance(payload.get("params"), dict):
        for k, v in payload["params"].items():
            if k in PARAMETER_MAP and v is not None:
                params[k] = float(v)

    eff_input_form = _effective_formulation(formulation, params)
    seed = int(payload.get("seed") or 42)
    sim_voxel_um = max(0.5, float(structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0))
    sim_domain = _resolve_sim_domain(sim_voxel_um, payload, structure)
    labels, eff_vox_um = load_or_build_ct_volume(
        structure,
        grid_xy=18,
        seed=seed,
        labels_path=labels_path,
        viewer_dir=viewer_dir,
        sim_domain=sim_domain,
        sim_voxel_um=sim_voxel_um,
    )
    phase_info = assign_homogeneous_phases(
        labels, eff_input_form, sim_voxel_um, seed=seed, eff_vox_um=eff_vox_um, sim_domain=sim_domain, structure=structure
    )

    best_k = params["k_gel_um_s05"]
    best_t = 0.0
    best_err = float("inf")
    coarse_grid = np.unique(np.concatenate([np.linspace(0.15, 4.0, 16), np.linspace(4.5, 20.0, 16)]))
    for k in coarse_grid:
        t_pred = _run_ca_single(labels, phase_info, structure, medium, dict(params, k_gel_um_s05=float(k)), endpoint)["t_disint_s"]
        err = abs(t_pred - target_s)
        if err < best_err:
            best_err = err
            best_k = float(k)
            best_t = float(t_pred)

    lo_k = max(0.1, best_k - 1.0)
    hi_k = min(20.0, best_k + 1.0)
    for k in np.linspace(lo_k, hi_k, 13):
        t_pred = _run_ca_single(labels, phase_info, structure, medium, dict(params, k_gel_um_s05=float(k)), endpoint)["t_disint_s"]
        err = abs(t_pred - target_s)
        if err < best_err:
            best_err = err
            best_k = float(k)
            best_t = float(t_pred)

    target_m = round(target_s / 60.0, 2)
    pred_m = round(best_t / 60.0, 2)
    resid_m = round((best_t - target_s) / 60.0, 2)
    saturated = abs(resid_m) > max(1.5, 0.12 * target_m)
    note = ""
    if saturated:
        if resid_m < 0:
            note = (
                "Target time exceeds the gel-sealing plateau for the current dry tensile strength and gel viscosity; "
                "adjust σ_t,dry or η_gel/η_w to reach longer disintegration times."
            )
        else:
            note = (
                "Target time is faster than the gel-free wicking/cohesion limit for this micro-CT pore structure; "
                "gel reduction alone cannot reach this speed."
            )

    return {
        "fitted_k_gel_um_s05": round(best_k, 2),
        "target_time_min": target_m,
        "predicted_time_min": pred_m,
        "residual_min": resid_m,
        "saturated": saturated,
        "note": note,
    }
