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


def load_or_build_ct_volume(
    structure: dict[str, Any],
    *,
    grid_xy: int = 38,
    seed: int = 42,
    labels_path: Path | None = None,
    viewer_dir: Path | None = None,
    return_origin: bool = False,
) -> tuple[Any, ...]:
    """Return a 3D segmented tablet label grid (0=air, 1=solid, 2=open pore, 3=closed pore)
    and its effective physical voxel edge size in µm (plus optional ``ct_origin`` string).

    Priority:
    1. Real ``tabpore`` segmented micro-CT volume from ``viewer_dir`` (``labels_*.png`` atlas).
    2. Real ``labels.npy`` volume if supplied via ``labels_path``.
    3. Calibrated full-tablet 3D micro-CT benchmark volume matching the scan's measured
       diameter, thickness, open/closed porosity, and effective pore radius.
    """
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


def assign_homogeneous_phases(
    labels: np.ndarray,
    formulation: list[dict[str, Any]],
    sim_voxel_um: float,
    *,
    seed: int = 42,
) -> dict[str, Any]:
    """Map formulation components homogeneously across micro-CT solid voxels (``labels == 1``)
    using each component's full volume particle-size distribution (empirical PSD bins or
    split log-normal distribution from D10/D50/D90).

    - Each component's volume splits continuously at ``d_res = 1.4 * sim_voxel_um``:
      * ``phi_res_i = phi_i * f_resolved_i`` is placed as polydisperse 3D particle domains
        whose sizes are sampled from the resolved tail of that component's volume PSD.
      * ``phi_sub_i = phi_i * f_subvoxel_i`` is carried homogeneously inside the sub-voxel
        effective-medium blend matrix (``PHASE_HOMOG_BLEND``) and across solid voxels.
    - Performs a direct 3D 6-connected spanning-cluster percolation check on the ASD phase.
    """
    conv = weight_to_volume_fractions([r for r in formulation if float(r.get("weight_pct", 0.0)) > 0])
    if not conv:
        conv = weight_to_volume_fractions(EXEMPLARS["exemplar_scan_a"]["formulation"])

    solid_mask = labels == 1
    n_solid = int(solid_mask.sum())
    phase_map = np.zeros(labels.shape, dtype=np.uint8)
    phase_map[labels == 2] = PHASE_PORE_OPEN
    phase_map[labels == 3] = PHASE_PORE_CLOSED

    enriched: list[dict[str, Any]] = []
    resolved_list: list[dict[str, Any]] = []
    subvoxel_list: list[dict[str, Any]] = []
    for c in conv:
        psd_dist = psd_volume_distribution(c, sim_voxel_um)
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
        item["d50_to_voxel"] = round(psd_dist["d50_um"] / max(sim_voxel_um, 1.0), 2)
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

    if n_solid == 0:
        asd_spanning = False
    elif total_phi_res <= 0.05:
        # Coarse voxel scale: essentially all solid particles are sub-voxel -> homogeneous effective medium
        phase_map[solid_mask] = PHASE_HOMOG_BLEND
        asd_spanning = phi_asd_total >= PERCOLATION_REFS["site_sc_6"]["value"]
    else:
        # Place polydisperse 3D particle domains drawn from each component's resolved volume PSD tail,
        # reserving exact solid volume fraction total_phi_sub for the fine sub-voxel blend matrix.
        nz, ny, nx = labels.shape
        coords = np.argwhere(solid_mask)
        assigned = np.full(labels.shape, -1, dtype=np.int16)
        phase_map[solid_mask] = PHASE_HOMOG_BLEND

        # Only place explicit domains for components with non-trivial resolved volume quota
        active_res = [c for c in enriched if c["phi_resolved"] > 0.005]
        # Order smallest resolved quota first so minor phases (CCS, salt) get crisp polydisperse pockets
        active_res.sort(key=lambda c: c["phi_resolved"])

        # Fast polydisperse particle seeding on the 3D solid voxel mask
        for idx, c in enumerate(active_res):
            target_vox = int(round(n_solid * c["phi_resolved"]))
            if target_vox <= 0:
                continue
            p_code = ROLE_TO_PHASE.get(c.get("role", "asd_polymer"), PHASE_ASD)
            rbins = c.get("_resolved_bins") or [{"d_um": c["resolved_mean_um"], "w": 1.0}]
            d_vals = np.array([b["d_um"] for b in rbins], dtype=np.float32)
            w_vals = np.array([b["w"] for b in rbins], dtype=np.float64)
            w_vals /= max(float(w_vals.sum()), 1e-9)

            placed = 0
            # Sample candidate centers uniformly from unassigned solid voxels
            avail_mask = solid_mask & (assigned < 0)
            avail_coords = np.argwhere(avail_mask)
            if len(avail_coords) == 0:
                break

            if len(active_res) == 1 and total_phi_sub <= 0.05:
                phase_map[avail_mask] = p_code
                assigned[avail_mask] = idx
                continue

            # Stamp polydisperse spherical domains whose diameters are sampled from the PSD tail
            max_draws = min(1600, max(40, target_vox))
            sampled_d = rng.choice(d_vals, size=max_draws, p=w_vals)
            # Map physical diameter to voxel radius (clamped sensibly to grid size)
            radii_vox = np.clip((sampled_d / max(sim_voxel_um, 1.0)) * 0.5, 0.75, max(2.0, nx * 0.14))
            perm = rng.integers(0, len(avail_coords), size=max_draws)

            for k in range(max_draws):
                if placed >= target_vox:
                    break
                cz0, cy0, cx0 = avail_coords[perm[k]]
                if assigned[cz0, cy0, cx0] >= 0:
                    continue
                rad = float(radii_vox[k])
                ri = int(math.ceil(rad))
                z0, z1 = max(0, cz0 - ri), min(nz, cz0 + ri + 1)
                y0, y1 = max(0, cy0 - ri), min(ny, cy0 + ri + 1)
                x0, x1 = max(0, cx0 - ri), min(nx, cx0 + ri + 1)
                sub_avail = solid_mask[z0:z1, y0:y1, x0:x1] & (assigned[z0:z1, y0:y1, x0:x1] < 0)
                if not sub_avail.any():
                    continue
                zz, yy, xx = np.ogrid[z0:z1, y0:y1, x0:x1]
                sphere = ((zz - cz0) ** 2 + (yy - cy0) ** 2 + (xx - cx0) ** 2) <= (rad * rad + 0.25)
                hit = sub_avail & sphere
                n_hit = int(hit.sum())
                if n_hit == 0:
                    continue
                assigned[z0:z1, y0:y1, x0:x1][hit] = idx
                phase_map[z0:z1, y0:y1, x0:x1][hit] = p_code
                placed += n_hit

            # Top up any tiny remaining quota smoothly via random available solid voxels
            rem_need = target_vox - placed
            if rem_need > 0:
                rem_coords = np.argwhere(solid_mask & (assigned < 0))
                if len(rem_coords) > 0:
                    take = min(rem_need, len(rem_coords))
                    sel = rem_coords[rng.choice(len(rem_coords), size=take, replace=False)]
                    assigned[sel[:, 0], sel[:, 1], sel[:, 2]] = idx
                    phase_map[sel[:, 0], sel[:, 1], sel[:, 2]] = p_code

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
        "components": clean_comps,
        "resolved": [c for c in clean_comps if c["f_resolved"] > 0.05],
        "subvoxel": [c for c in clean_comps if c["f_subvoxel"] > 0.05],
        "resolved_vol_pct": round(100.0 * total_phi_res, 1),
        "subvoxel_vol_pct": round(100.0 * total_phi_sub, 1),
        "blend_mode": blend_mode,
        "sim_voxel_um": float(sim_voxel_um),
        "asd_volume_fraction": round(phi_asd_total, 4),
        "asd_percolating_3d": bool(asd_spanning),
        "percolation_pc_ref": PERCOLATION_REFS["site_sc_6"]["value"],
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
    # Distance from tablet exterior (in voxel steps) + pore throat radii
    depth_vox = ndimage.distance_transform_edt(envelope).astype(np.float32)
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


def _choose_full_grid_xy(sim_voxel_um: float, payload: dict[str, Any]) -> int:
    if "grid_xy" in payload:
        return int(_clamp(int(payload["grid_xy"]), 16, 56))
    return 44 if sim_voxel_um <= 12 else 38 if sim_voxel_um <= 30 else 32 if sim_voxel_um <= 60 else 24


def preview_ct_tablet(
    payload: dict[str, Any],
    *,
    labels_path: Path | None = None,
    viewer_dir: Path | None = None,
) -> dict[str, Any]:
    """Fast full-tablet 3D micro-CT voxel & PSD homogeneous phase preview (for Tab 1)."""
    ex_id = payload.get("exemplar_id")
    base_ex = EXEMPLARS.get(ex_id) if ex_id in EXEMPLARS else EXEMPLARS["exemplar_scan_a"]
    structure = dict(base_ex["structure"])
    if isinstance(payload.get("structure"), dict):
        structure.update({k: v for k, v in payload["structure"].items() if v is not None})
    formulation = payload.get("formulation") or base_ex["formulation"]
    seed = int(payload.get("seed") or 42)
    sim_voxel_um = float(structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0)
    g_xy = _choose_full_grid_xy(sim_voxel_um, payload)

    labels, eff_vox_um, ct_origin = load_or_build_ct_volume(
        structure, grid_xy=g_xy, seed=seed, labels_path=labels_path, viewer_dir=viewer_dir, return_origin=True
    )
    phase_info = assign_homogeneous_phases(labels, formulation, sim_voxel_um, seed=seed)
    envelope = labels > 0
    env_coords = np.argwhere(envelope)
    nz, ny, nx = labels.shape
    ph_vec = phase_info["phase_map"][env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
    ct_vec = labels[env_coords[:, 0], env_coords[:, 1], env_coords[:, 2]]
    n_env = max(1, int(envelope.sum()))
    return {
        "ct_origin": ct_origin,
        "structure": dict(structure, sim_voxel_um=sim_voxel_um, eff_grid_voxel_um=round(eff_vox_um, 1)),
        "effective_formulation": phase_info["components"],
        "voxel_blend": {
            "sim_voxel_um": sim_voxel_um,
            "blend_mode": phase_info["blend_mode"],
            "resolved_vol_pct": phase_info["resolved_vol_pct"],
            "subvoxel_vol_pct": phase_info["subvoxel_vol_pct"],
            "n_resolved": len(phase_info["resolved"]),
            "n_subvoxel": len(phase_info["subvoxel"]),
            "asd_percolating_3d": phase_info["asd_percolating_3d"],
        },
        "ct_stats": {
            "n_envelope_voxels": int(len(env_coords)),
            "solid_pct": round(100.0 * float((ct_vec == 1).sum()) / n_env, 1),
            "open_pore_pct": round(100.0 * float((ct_vec == 2).sum()) / n_env, 1),
            "closed_pore_pct": round(100.0 * float((ct_vec == 3).sum()) / n_env, 1),
        },
        "tablet_3d": {
            "shape_zyx": [int(nz), int(ny), int(nx)],
            "spacing_xyz_um": [round(eff_vox_um, 2), round(eff_vox_um, 2), round(eff_vox_um, 2)],
            "n_voxels": int(len(env_coords)),
            "coords_b64": base64.b64encode(env_coords.astype(np.uint8).tobytes()).decode("ascii"),
            "ct_labels_b64": base64.b64encode(ct_vec.astype(np.uint8).tobytes()).decode("ascii"),
            "phases_b64": base64.b64encode(ph_vec.astype(np.uint8).tobytes()).decode("ascii"),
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
    sim_voxel_um = float(structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0)
    g_xy = _choose_full_grid_xy(sim_voxel_um, payload)

    labels, eff_vox_um, ct_origin = load_or_build_ct_volume(
        structure, grid_xy=g_xy, seed=seed, labels_path=labels_path, viewer_dir=viewer_dir, return_origin=True
    )
    phase_info = assign_homogeneous_phases(labels, eff_input_form, sim_voxel_um, seed=seed)

    # Primary 3D CA run on the full voxelized tablet (with 16 snapshots)
    main = _run_ca_single(labels, phase_info, structure, medium, params, endpoint, capture_snapshots=True)
    if "ca_3d" in main:
        main["ca_3d"]["spacing_xyz_um"] = [round(eff_vox_um, 2), round(eff_vox_um, 2), round(eff_vox_um, 2)]
    t0 = main["t_disint_s"]

    # Fast coarse grid (18x18) derived directly from the SAME CT labels (no redundant PNG/file decode!)
    ko_labels, _ = _resample_ct_labels(labels, 18, eff_vox_um)
    ko_phase = assign_homogeneous_phases(ko_labels, eff_input_form, sim_voxel_um, seed=seed)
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

    origin_lbl = "Real tabpore micro-CT volume" if ct_origin == "tabpore_real_ct" else "Benchmark CT volume"
    return {
        "engine_mode": "ca_3d_v1",
        "ct_origin": ct_origin,
        "engine_notice": (
            f"{origin_lbl} · full tablet grid {list(labels.shape)} ({main['ca_3d']['n_voxels']:,} voxels) · "
            f"PSD blend: {phase_info['resolved_vol_pct']:.0f}% resolved / {phase_info['subvoxel_vol_pct']:.0f}% sub-voxel at Δx = {sim_voxel_um:g} µm"
        ),
        "structure": dict(structure, sim_voxel_um=sim_voxel_um, eff_grid_voxel_um=round(eff_vox_um, 1)),
        "medium": medium,
        "endpoint": endpoint,
        "seed": seed,
        "effective_formulation": phase_info["components"],
        "voxel_blend": {
            "sim_voxel_um": sim_voxel_um,
            "blend_mode": phase_info["blend_mode"],
            "resolved_vol_pct": phase_info["resolved_vol_pct"],
            "subvoxel_vol_pct": phase_info["subvoxel_vol_pct"],
            "n_resolved": len(phase_info["resolved"]),
            "n_subvoxel": len(phase_info["subvoxel"]),
            "asd_percolating_3d": phase_info["asd_percolating_3d"],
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
    sim_voxel_um = float(structure.get("sim_voxel_um") or structure.get("voxel_size_um") or 25.0)
    labels, _ = load_or_build_ct_volume(
        structure, grid_xy=18, seed=seed, labels_path=labels_path, viewer_dir=viewer_dir
    )
    phase_info = assign_homogeneous_phases(labels, eff_input_form, sim_voxel_um, seed=seed)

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

    return {
        "fitted_k_gel_um_s05": round(best_k, 2),
        "target_time_min": round(target_s / 60.0, 2),
        "predicted_time_min": round(best_t / 60.0, 2),
        "residual_min": round((best_t - target_s) / 60.0, 2),
    }
