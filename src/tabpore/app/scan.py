"""Find the scan in an upload, and look at a scan before it is analysed: size, voxel size, previews."""

from __future__ import annotations

import io
import os
from pathlib import Path

import numpy as np

from ..io import SLICE_EXTS, VolumeSource

VOLUME_EXTS = {".tif", ".tiff", ".mhd", ".mha", ".raw", ".vol", ".bin", ".npy"}
WORK_BYTES_PER_VOXEL = 15      # low-memory mode: intermediate volumes on disk while it runs
SECONDS_PER_MVOXEL_2CORES = 1.0  # measured on 0.9-billion-voxel scans: 15 min on 2 cores


def resolve_upload(folder: Path) -> Path:
    """The scan among uploaded files: one volume file, a MetaImage header, or the folder of slices."""
    files = [p for p in folder.rglob("*") if p.is_file()]
    if not files:
        raise ValueError("The upload is empty.")
    heads = [p for p in files if p.suffix.lower() in (".mhd", ".mha")]
    if heads:
        return heads[0]
    vols = [p for p in files if p.suffix.lower() in VOLUME_EXTS - {".tif", ".tiff"}]
    images = [p for p in files if p.suffix.lower() in SLICE_EXTS]
    if len(images) >= 2:  # slices: the folder holding the most of them
        by_dir: dict[Path, int] = {}
        for p in images:
            by_dir[p.parent] = by_dir.get(p.parent, 0) + 1
        best = max(by_dir, key=by_dir.get)
        if by_dir[best] >= 2:
            return best
    if len(images) == 1:
        return images[0]
    if vols:
        return max(vols, key=lambda p: p.stat().st_size)
    raise ValueError("No scan found in the upload. Give a folder of slice images (TIFF, PNG, BMP, JPEG), "
                     "a multi-page TIFF, a .mhd/.mha, .raw or .npy volume.")


def _size_of(path: Path) -> tuple[int, int]:
    if path.is_dir():
        files = [p for p in path.iterdir() if p.is_file()]
        return sum(p.stat().st_size for p in files), len(files)
    if path.suffix.lower() == ".mhd":
        total, n = path.stat().st_size, 1
        for line in path.read_text(errors="ignore").splitlines():
            if line.split("=")[0].strip() == "ElementDataFile":
                data = path.parent / line.split("=", 1)[1].strip()
                if data.is_file():
                    total, n = total + data.stat().st_size, 2
        return total, n
    return path.stat().st_size, 1


def _png(img: np.ndarray, lo: float, hi: float, size: tuple[int, int]) -> bytes:
    from PIL import Image

    g = np.clip((img.astype(np.float32) - lo) / max(hi - lo, 1e-6) * 255 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(g, "L")
    if im.size != size:
        im = im.resize(size, Image.BILINEAR)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def inspect_scan(path: Path, load: dict | None = None, preview_px: int = 480, n_planes: int = 160) -> tuple[dict, dict]:
    """Facts about a scan and two preview images (a horizontal slice and a side view)."""
    from ..config import Config
    from ..pipeline import _physical_memory_gb, in_memory_need_gb, use_low_memory

    load = {k: v for k, v in (load or {}).items() if v not in (None, "", [])}
    src = VolumeSource(path, **load)
    try:
        Z, Y, X = (int(s) for s in src.shape)
        meta = src.meta
        zs = np.unique(np.linspace(0, Z - 1, min(Z, n_planes)).round().astype(int))
        side = np.empty((zs.size, X), np.float32)
        side_y = np.empty((zs.size, Y), np.float32)
        sample = []
        for k, z in enumerate(zs):
            pl = src.read(int(z), int(z) + 1)[0]
            side[k] = pl[Y // 2, :]
            side_y[k] = pl[:, X // 2]
            sample.append(pl[::8, ::8].ravel())
        mid = src.read(Z // 2, Z // 2 + 1)[0]
    finally:
        src.close()
    vals = np.concatenate(sample + [mid.ravel()[::4]]).astype(np.float64)
    lo, hi = np.percentile(vals, [0.5, 99.5])
    hist, edges = np.histogram(vals, bins=64, range=(float(vals.min()), float(vals.max()) + 1e-9))

    def fit(w, h):
        k = preview_px / max(w, h)
        return max(1, round(w * k)), max(1, round(h * k))

    previews = {
        "xy": _png(mid, lo, hi, fit(X, Y)),
        "xz": _png(side[::-1], lo, hi, fit(X, Z)),    # top of the scan at the top
        "yz": _png(side_y[::-1], lo, hi, fit(Y, Z)),
    }
    cfg = Config()
    n = Z * Y * X
    size, n_files = _size_of(path)
    ram = _physical_memory_gb()
    cores = os.cpu_count() or 1
    info = {
        "path": str(path), "name": path.name, "kind": "folder of slices" if path.is_dir() else path.suffix.lower().lstrip("."),
        "shape_zyx": [Z, Y, X], "dtype": str(meta.dtype), "n_voxels": n, "size_bytes": size, "n_files": n_files,
        "voxel_size_um": meta.voxel_size_um, "voxel_size_source": meta.voxel_size_source, "notes": meta.notes,
        "grey_range": [float(vals.min()), float(vals.max())],
        "display_range": [float(lo), float(hi)],
        "histogram": {"counts": hist.tolist(), "edges": [float(e) for e in edges]},
        "memory": {"in_memory_gb": round(in_memory_need_gb(n, cfg), 3), "ram_gb": round(ram, 1) if ram else None,
                   "low_memory_auto": bool(use_low_memory(cfg, (Z, Y, X))),
                   "work_disk_gb": round(n * WORK_BYTES_PER_VOXEL / 1e9, 1)},
        "estimate_minutes": round(max(0.2, estimate_minutes(n, cores)), 1),
        "cores": cores,
        "preview_sizes": {k: list(_png_size(v)) for k, v in previews.items()},
    }
    return info, previews


def read_calibration_slice(
    path: Path,
    z: int,
    load: dict | None = None,
    max_px: int = 224,
    display_range: tuple[float, float] | None = None,
) -> dict:
    """Read one horizontal slice downsampled to uint8 + approximate 2D tablet mask for live calibration."""
    import base64
    from PIL import Image
    from scipy import ndimage
    from skimage.filters import threshold_otsu

    load = {k: v for k, v in (load or {}).items() if v not in (None, "", [])}
    src = VolumeSource(path, **load)
    try:
        Z, Y, X = (int(s) for s in src.shape)
        zi = max(0, min(Z - 1, int(z)))
        pl = src.read(zi, zi + 1)[0].astype(np.float32)
    finally:
        src.close()

    if display_range and len(display_range) == 2 and display_range[1] > display_range[0]:
        lo, hi = float(display_range[0]), float(display_range[1])
    else:
        lo, hi = (float(v) for v in np.percentile(pl, [0.5, 99.5]))
        if hi <= lo:
            lo, hi = float(pl.min()), float(pl.max()) + 1.0

    scale = min(1.0, max_px / max(X, Y))
    w = max(16, round(X * scale))
    h = max(16, round(Y * scale))
    g = np.clip((pl - lo) / max(hi - lo, 1e-6) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(g, "L")
    if im.size != (w, h):
        im = im.resize((w, h), Image.BILINEAR)
    arr = np.asarray(im, dtype=np.uint8)

    # Approximate 2D tablet envelope (largest solid region, hole-filled and lightly closed)
    try:
        thr = threshold_otsu(arr)
        solid = arr > thr
        lbl, n_comp = ndimage.label(solid)
        if n_comp > 0:
            sizes = np.bincount(lbl.ravel())
            sizes[0] = 0
            mask = lbl == int(np.argmax(sizes))
            r_px = max(2, min(8, round(min(w, h) * 0.025)))
            yy, xx = np.ogrid[-r_px:r_px + 1, -r_px:r_px + 1]
            disk = xx * xx + yy * yy <= r_px * r_px
            mask = ndimage.binary_closing(mask, structure=disk)
            mask = ndimage.binary_fill_holes(mask)
        else:
            mask = np.ones_like(arr, dtype=bool)
    except Exception:
        mask = np.ones_like(arr, dtype=bool)

    return {
        "z": zi,
        "Z": Z,
        "w": w,
        "h": h,
        "lo": lo,
        "hi": hi,
        "grey_b64": base64.b64encode(arr.tobytes()).decode("ascii"),
        "mask_b64": base64.b64encode(mask.astype(np.uint8).tobytes()).decode("ascii"),
    }


def _png_size(data: bytes) -> tuple[int, int]:
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def estimate_minutes(n_voxels: int, cores: int) -> float:
    return n_voxels / 1e6 * SECONDS_PER_MVOXEL_2CORES * max(0.5, (2 / max(cores, 1)) ** 0.7) / 60


__all__ = ["resolve_upload", "inspect_scan", "read_calibration_slice", "estimate_minutes"]
