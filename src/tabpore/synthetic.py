"""Synthetic micro-CT of a biconvex tablet with known ground truth.

Used by the tests and by ``tabpore demo`` to check that the pipeline recovers a
known porosity under realistic blur, noise and beam-hardening cupping.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage as ndi

PRESETS = {
    "tiny": dict(shape=(48, 84, 84), diameter=68, band=22, cap=5),
    "small": dict(shape=(80, 140, 140), diameter=116, band=36, cap=8),
    "medium": dict(shape=(128, 232, 232), diameter=200, band=60, cap=12),
}


@dataclass
class Phantom:
    volume: np.ndarray          # uint16 grey values (z, y, x)
    envelope: np.ndarray        # bool, true tablet volume
    pores: np.ndarray           # bool, true pores (inside envelope)
    voxel_size_um: float
    params: dict = field(default_factory=dict)

    @property
    def porosity_percent(self) -> float:
        return 100.0 * self.pores.sum() / self.envelope.sum()


def _paint_balls(target: np.ndarray, centers, radii, limit: np.ndarray | None = None,
                 stop_at: int | None = None) -> int:
    """Set balls to True in ``target``; returns how many new voxels inside ``limit``."""
    added = 0
    Z, Y, X = target.shape
    for (cz, cy, cx), r in zip(centers, radii):
        ri = int(np.ceil(r))
        z0, z1 = max(0, cz - ri), min(Z, cz + ri + 1)
        y0, y1 = max(0, cy - ri), min(Y, cy + ri + 1)
        x0, x1 = max(0, cx - ri), min(X, cx + ri + 1)
        zz, yy, xx = np.ogrid[z0:z1, y0:y1, x0:x1]
        ball = (zz - cz) ** 2 + (yy - cy) ** 2 + (xx - cx) ** 2 <= r * r
        sub = target[z0:z1, y0:y1, x0:x1]
        new = ball & ~sub
        if limit is not None:
            new &= limit[z0:z1, y0:y1, x0:x1]
        added += int(new.sum())
        sub |= ball
        if stop_at is not None and added >= stop_at:
            break
    return added


def make_tablet_phantom(
    preset: str = "small",
    *,
    porosity: float = 0.10,
    pore_radius: tuple[float, float] = (1.5, 4.5),
    api_fraction: float = 0.25,
    api_radius: float = 2.5,
    air: float = 0.12,
    excipient: float = 0.50,
    api: float = 0.78,
    blur_sigma: float = 0.8,
    noise_sigma: float = 0.03,
    cupping: float = 0.06,
    voxel_size_um: float = 10.0,
    seed: int = 0,
) -> Phantom:
    """Biconvex tablet lying flat (compression axis = array axis 0) in air.

    Pores are random balls inside the tablet (some cut the surface, so open and
    closed pores both occur); dense API particles are brighter than the excipient.
    The image is blurred (detector point-spread), darkened towards the centre
    (beam-hardening cupping), given Gaussian noise and stored as uint16.
    """
    p = dict(PRESETS[preset])
    shape = p.pop("shape")
    rng = np.random.default_rng(seed)
    Z, Y, X = shape
    zz, yy, xx = np.ogrid[:Z, :Y, :X]
    cz, cy, cx = (Z - 1) / 2, (Y - 1) / 2, (X - 1) / 2
    R = p["diameter"] / 2
    r = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    face = p["band"] / 2 + p["cap"] * np.clip(1 - (r / R) ** 2, 0, None)
    envelope = (r <= R) & (np.abs(zz - cz) <= face)

    env_idx = np.flatnonzero(envelope)
    n_env = env_idx.size

    def random_balls(n, rlo, rhi):
        c = np.stack(np.unravel_index(rng.choice(env_idx, n), shape), axis=1)
        return c, rng.uniform(rlo, rhi, n)

    pores = np.zeros(shape, bool)
    target = int(porosity * n_env)
    got = 0
    while got < target:
        c, rad = random_balls(64, *pore_radius)
        got += _paint_balls(pores, c, rad, limit=envelope, stop_at=target - got)
    pores &= envelope

    api_mask = np.zeros(shape, bool)
    solid = envelope & ~pores
    target_api = int(api_fraction * solid.sum())
    got = 0
    while got < target_api:
        c, rad = random_balls(64, api_radius * 0.7, api_radius * 1.3)
        got += _paint_balls(api_mask, c, rad, limit=solid, stop_at=target_api - got)

    vol = np.full(shape, air, np.float32)
    vol[solid] = excipient
    vol[solid & api_mask] = api
    if cupping:
        rho = np.clip(r / R, 0, 1).astype(np.float32)
        vol *= 1.0 - cupping * (1.0 - rho**2)
    vol = ndi.gaussian_filter(vol, blur_sigma) if blur_sigma else vol
    vol += rng.normal(0.0, noise_sigma, shape).astype(np.float32)
    vol = (np.clip(vol, 0.0, 1.0) * 65535).astype(np.uint16)
    params = dict(preset=preset, porosity_target=porosity, pore_radius=pore_radius, api_fraction=api_fraction,
                  blur_sigma=blur_sigma, noise_sigma=noise_sigma, cupping=cupping, seed=seed, **p)
    return Phantom(vol, envelope, pores, voxel_size_um, params)
