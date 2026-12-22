"""Small, memory-conscious helpers shared by the analysis modules.

All arrays are indexed (z, y, x) = (slice, row, column).
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from typing import Iterator

import numpy as np
from scipy import ndimage as ndi

log = logging.getLogger("tabpore")

_STRUCTS = {
    6: ndi.generate_binary_structure(3, 1),
    18: ndi.generate_binary_structure(3, 2),
    26: ndi.generate_binary_structure(3, 3),
}


def structure(connectivity: int) -> np.ndarray:
    """3D structuring element for 6-, 18- or 26-connectivity."""
    try:
        return _STRUCTS[int(connectivity)]
    except KeyError as exc:
        raise ValueError("connectivity must be 6, 18 or 26") from exc


def n_threads() -> int:
    return max(1, os.cpu_count() or 1)


def edt(mask: np.ndarray) -> np.ndarray:
    """Euclidean distance (voxels) from every True voxel to the nearest False voxel.

    Voxels outside the array are *not* treated as background. Returns float32.
    An all-True mask has no background and returns +inf everywhere.
    """
    m = np.ascontiguousarray(mask, dtype=bool)
    if not m.any():
        return np.zeros(m.shape, np.float32)
    if m.all():
        return np.full(m.shape, np.inf, np.float32)
    try:
        import edt as _edt  # fast, multithreaded, float32
    except ImportError:  # pragma: no cover - edt is installed with porespy
        return ndi.distance_transform_edt(m).astype(np.float32)
    return _edt.edt(m, black_border=False, parallel=n_threads())


def label(mask: np.ndarray, connectivity: int = 26) -> tuple[np.ndarray, int]:
    lab, n = ndi.label(mask, structure=structure(connectivity))
    return lab, int(n)


def largest_component(mask: np.ndarray, connectivity: int = 26) -> np.ndarray:
    lab, n = label(mask, connectivity)
    if n == 0:
        return np.zeros(mask.shape, bool)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    return lab == int(sizes.argmax())


def remove_small_components(mask: np.ndarray, min_size: int, connectivity: int = 26) -> np.ndarray:
    """Drop connected components with fewer than ``min_size`` voxels."""
    if min_size <= 1:
        return mask.copy()
    lab, n = label(mask, connectivity)
    if n == 0:
        return mask.copy()
    keep = np.bincount(lab.ravel()) >= min_size
    keep[0] = False
    return keep[lab]


def binary_closing_ball(mask: np.ndarray, radius: float) -> np.ndarray:
    """Morphological closing with a Euclidean ball, done with two distance transforms.

    Exact for a digital ball (x^2+y^2+z^2 <= r^2) and much faster than a
    structuring-element closing for large radii. The array is padded so that the
    closing is not clipped at the volume border.
    """
    if radius <= 0:
        return mask.copy()
    r = float(radius)
    pad = int(np.ceil(r)) + 1
    m = np.pad(np.asarray(mask, bool), pad, mode="constant", constant_values=False)
    dilated = edt(~m) <= r
    del m
    closed = edt(dilated) > r
    del dilated
    inner = tuple(slice(pad, -pad) for _ in range(3))
    return np.ascontiguousarray(closed[inner])


def faces(arr: np.ndarray) -> Iterator[np.ndarray]:
    """The six boundary faces of a 3D array (views)."""
    yield arr[0]
    yield arr[-1]
    yield arr[:, 0]
    yield arr[:, -1]
    yield arr[:, :, 0]
    yield arr[:, :, -1]


def touches_border(mask: np.ndarray) -> bool:
    return any(bool(f.any()) for f in faces(mask))


def border_labels(lab: np.ndarray, n: int) -> np.ndarray:
    """Boolean lookup table (length n+1): True for labels present on any array face."""
    table = np.zeros(n + 1, bool)
    for f in faces(lab):
        table[np.unique(f)] = True
    table[0] = False
    return table


def fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill cavities that are not connected (6-connectivity) to the array border.

    Equivalent to ``scipy.ndimage.binary_fill_holes`` but uses one labelling pass
    instead of an iterative propagation, which is much faster on large volumes.
    """
    lab, n = ndi.label(~mask)
    if n == 0:
        return mask.copy()
    outside = border_labels(lab, n)
    return ~outside[lab]


def dilate6(mask: np.ndarray) -> np.ndarray:
    """One-voxel dilation with the 6-neighbourhood (cheap, exact)."""
    out = mask.copy()
    out[1:] |= mask[:-1]
    out[:-1] |= mask[1:]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    out[:, :, 1:] |= mask[:, :, :-1]
    out[:, :, :-1] |= mask[:, :, 1:]
    return out


def sample_values(vol: np.ndarray, n: int, seed: int = 0) -> np.ndarray:
    """Random sample of voxel values (without copying the whole volume)."""
    flat = vol.reshape(-1)
    if flat.size <= n:
        return np.array(flat)
    idx = np.random.default_rng(seed).integers(0, flat.size, n)
    return flat[idx]


def sample_coords(mask: np.ndarray, n: int, seed: int = 0) -> np.ndarray:
    """Up to ~n random (z, y, x) coordinates of True voxels, as float64 (k, 3)."""
    flat = mask.reshape(-1)
    total = int(np.count_nonzero(flat))
    if total == 0:
        return np.zeros((0, 3))
    if total <= n:
        idx = np.flatnonzero(flat)
    else:
        rng = np.random.default_rng(seed)
        draw = min(flat.size, int(n * flat.size / total * 1.2) + 1000)
        cand = rng.integers(0, flat.size, draw)
        idx = cand[flat[cand]]
    return np.stack(np.unravel_index(idx, mask.shape), axis=1).astype(np.float64)


def slab_ranges(n: int, chunk: int = 32) -> Iterator[tuple[int, int]]:
    for z0 in range(0, n, chunk):
        yield z0, min(n, z0 + chunk)


@contextmanager
def step(name: str):
    t0 = time.perf_counter()
    log.info("%s ...", name)
    yield
    log.info("%s done (%.1f s)", name, time.perf_counter() - t0)


def jsonable(obj):
    """Recursively convert numpy / pathlib objects into JSON-serialisable types."""
    from pathlib import Path

    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return jsonable(obj.tolist())
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if not np.isfinite(f) else f
    if isinstance(obj, Path):
        return str(obj)
    return obj
