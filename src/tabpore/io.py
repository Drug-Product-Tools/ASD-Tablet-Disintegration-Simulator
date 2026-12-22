"""Loading micro-CT reconstructions and writing masks.

Supported inputs
----------------
* a folder of 2D slices (TIFF, PNG, BMP, JPEG) - e.g. Bruker SkyScan/NRecon output
* a multi-page TIFF (incl. ImageJ/Fiji hyperstacks)
* MetaImage ``.mhd`` + ``.raw`` or single-file ``.mha``
* raw binary ``.raw`` / ``.vol`` (shape and dtype must be given)
* NumPy ``.npy``

Volumes are returned as C-contiguous arrays indexed (z, y, x). Cropping and
binning are applied slice-by-slice while loading so that a full-resolution copy
never has to fit in memory.
"""

from __future__ import annotations

import logging
import re
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

log = logging.getLogger("tabpore")

SLICE_EXTS = {".tif", ".tiff", ".png", ".bmp", ".jpg", ".jpeg"}

_MET_TYPES = {
    "MET_UCHAR": np.uint8,
    "MET_CHAR": np.int8,
    "MET_USHORT": np.uint16,
    "MET_SHORT": np.int16,
    "MET_UINT": np.uint32,
    "MET_INT": np.int32,
    "MET_ULONG": np.uint64,
    "MET_LONG": np.int64,
    "MET_FLOAT": np.float32,
    "MET_DOUBLE": np.float64,
}

_UNIT_TO_UM = {
    "um": 1.0, "µm": 1.0, "\u00b5m": 1.0, "micron": 1.0, "microns": 1.0, "micrometer": 1.0,
    "mm": 1e3, "millimeter": 1e3, "nm": 1e-3, "nanometer": 1e-3, "m": 1e6, "cm": 1e4,
}


@dataclass
class VolumeMeta:
    """Where a volume came from and how it was loaded."""

    source: str
    shape: tuple[int, int, int] | None = None
    dtype: str | None = None
    voxel_size_um: float | None = None
    voxel_size_source: str = "unknown"
    source_shape: tuple[int, int, int] | None = None
    crop: list[int] | None = None
    bin_factor: int = 1
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class _Reader:
    """Uniform per-slice access to any supported source."""

    def __init__(self, n: int, get: Callable[[int], np.ndarray], voxel_size_um=None,
                 voxel_size_source="unknown", close: Callable[[], None] | None = None, notes=None):
        self.n = n
        self.get = get
        self.voxel_size_um = voxel_size_um
        self.voxel_size_source = voxel_size_source
        self.close = close or (lambda: None)
        self.notes = list(notes or [])


# ----------------------------------------------------------------------------- helpers

def _natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _name_pattern(name: str) -> str:
    return re.sub(r"\d+", "#", name.lower())


def list_slice_files(folder: str | Path, pattern: str | None = None) -> list[Path]:
    """Slice images in ``folder`` in natural order (slice2 before slice10).

    Without ``pattern``, files are grouped by their name with digits masked
    (``scan_rec0001.bmp`` -> ``scan_rec#.bmp``) and the largest group is used. This
    skips previews and thumbnails that sit next to the slices (e.g. ``*_spr.bmp``).
    """
    folder = Path(folder)
    if pattern:
        files = [p for p in folder.glob(pattern) if p.is_file()]
    else:
        images = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SLICE_EXTS]
        groups: dict[str, list[Path]] = {}
        for p in images:
            groups.setdefault(_name_pattern(p.name), []).append(p)
        files = max(groups.values(), key=len) if groups else []
        skipped = len(images) - len(files)
        if skipped:
            log.info("Ignoring %d image file(s) that do not follow the slice naming pattern", skipped)
    if not files:
        raise FileNotFoundError(f"No slice images ({', '.join(sorted(SLICE_EXTS))}) found in {folder}")
    return sorted(files, key=lambda p: _natural_key(p.name))


def _read_image(path: Path) -> np.ndarray:
    if path.suffix.lower() in (".tif", ".tiff"):
        import tifffile

        arr = tifffile.imread(path)
    else:
        from PIL import Image

        with Image.open(path) as im:
            arr = np.array(im)
    arr = np.squeeze(arr)
    if arr.ndim == 3 and arr.shape[-1] in (3, 4):  # greyscale saved as RGB(A)
        arr = arr[..., 0]
    if arr.ndim != 2:
        raise ValueError(f"{path.name}: expected a 2D slice, got shape {arr.shape}")
    return arr


def read_skyscan_voxel_size(folder: str | Path) -> tuple[float, str] | None:
    """Voxel size (µm) from a Bruker SkyScan/NRecon ``.log`` file in ``folder``.

    Uses ``Pixel Size (um)`` from the [Reconstruction] section (accounts for
    reconstruction binning); falls back to ``Image Pixel Size (um)``. The camera
    pixel size is deliberately ignored.
    """
    for log_path in sorted(Path(folder).glob("*.log")):
        try:
            text = log_path.read_text(errors="ignore")
        except OSError:
            continue
        m = re.search(r"^\s*Pixel Size \(um\)\s*=\s*([0-9.eE+-]+)", text, re.MULTILINE)
        if m is None:
            m = re.search(r"Image Pixel Size \(um\)\s*=\s*([0-9.eE+-]+)", text)
        if m is not None:
            try:
                value = float(m.group(1))
            except ValueError:
                continue
            if value > 0:
                return value, log_path.name
    return None


def _imagej_voxel_size(tf) -> float | None:
    """Voxel size (µm) from ImageJ/Fiji TIFF metadata, if calibrated."""
    meta = tf.imagej_metadata or {}
    unit = str(meta.get("unit", "")).strip().lower()
    scale = _UNIT_TO_UM.get(unit)
    if scale is None:
        return None
    try:
        num, den = tf.pages[0].tags["XResolution"].value
        px = den / num if num else None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        px = None
    if px is None or px <= 0 or px == 1.0:
        spacing = meta.get("spacing")
        return float(spacing) * scale if spacing else None
    return float(px) * scale


# ----------------------------------------------------------------------------- readers

def _folder_reader(folder: Path, pattern: str | None) -> _Reader:
    files = list_slice_files(folder, pattern)
    vs = read_skyscan_voxel_size(folder)
    notes = [f"{len(files)} slices, first: {files[0].name}"]
    return _Reader(
        len(files), lambda i: _read_image(files[i]),
        voxel_size_um=vs[0] if vs else None,
        voxel_size_source=f"SkyScan log ({vs[1]})" if vs else "unknown",
        notes=notes,
    )


def _tiff_reader(path: Path) -> _Reader:
    import tifffile

    tf = tifffile.TiffFile(path)
    try:
        series = tf.series[0]
        shape = tuple(s for s in series.shape if s != 1)
        vs = _imagej_voxel_size(tf)
        pages = series.pages
        per_page = (
            len(shape) == 3 and len(pages) == shape[0]
            and pages[0] is not None and len(pages[0].shape) == 2
        )
        if per_page:
            get = lambda i: np.asarray(pages[i].asarray())
            n = shape[0]
            close = tf.close
        else:
            arr = np.squeeze(series.asarray())
            tf.close()
            if arr.ndim == 4 and arr.shape[-1] in (3, 4):
                arr = arr[..., 0]
            if arr.ndim != 3:
                raise ValueError(f"{path.name}: expected a 3D stack, got shape {arr.shape}")
            get = lambda i: arr[i]
            n = arr.shape[0]
            close = None
    except Exception:
        tf.close()
        raise
    return _Reader(n, get, voxel_size_um=vs,
                   voxel_size_source="ImageJ TIFF metadata" if vs else "unknown", close=close)


def _parse_mhd(path: Path) -> tuple[dict, int]:
    header: dict[str, str] = {}
    offset = 0
    with open(path, "rb") as fh:
        while True:
            line = fh.readline()
            if not line:
                break
            text = line.decode("latin-1").strip()
            if "=" in text:
                key, value = (s.strip() for s in text.split("=", 1))
                header[key] = value
                if key == "ElementDataFile":
                    offset = fh.tell()
                    break
    return header, offset


def _mhd_reader(path: Path) -> _Reader:
    header, local_offset = _parse_mhd(path)
    try:
        dims = [int(v) for v in header["DimSize"].split()]
        dtype = np.dtype(_MET_TYPES[header["ElementType"]])
        data_file = header["ElementDataFile"]
    except KeyError as exc:
        raise ValueError(f"{path.name}: MetaImage header lacks {exc}") from exc
    if len(dims) != 3:
        raise ValueError(f"{path.name}: expected NDims = 3, got DimSize {dims}")
    if int(header.get("ElementNumberOfChannels", "1")) != 1:
        raise ValueError(f"{path.name}: multi-channel MetaImage is not supported")
    msb = header.get("BinaryDataByteOrderMSB", header.get("ElementByteOrderMSB", "False"))
    dtype = dtype.newbyteorder(">" if msb.lower() == "true" else "<")
    shape = (dims[2], dims[1], dims[0])  # DimSize is x y z
    if data_file.upper() == "LOCAL":
        raw_path, offset = path, local_offset
    else:
        if "%" in data_file or data_file.upper().startswith("LIST"):
            raise ValueError(f"{path.name}: multi-file MetaImage data is not supported")
        raw_path, offset = path.parent / data_file, 0
    header_size = int(header.get("HeaderSize", "0"))
    nbytes = int(np.prod(shape)) * dtype.itemsize
    if header_size == -1:
        offset = raw_path.stat().st_size - nbytes
    elif header_size > 0:
        offset += header_size

    if header.get("CompressedData", "False").lower() == "true":
        with open(raw_path, "rb") as fh:
            fh.seek(offset)
            buf = zlib.decompress(fh.read())
        arr = np.frombuffer(buf, dtype=dtype).reshape(shape)
    else:
        arr = np.memmap(raw_path, dtype=dtype, mode="r", offset=offset, shape=shape)

    vs, src, notes = _mhd_spacing_um(header)
    return _Reader(shape[0], lambda i: np.asarray(arr[i]), voxel_size_um=vs,
                   voxel_size_source=src, notes=notes)


def _mhd_spacing_um(header: dict) -> tuple[float | None, str, list[str]]:
    """Voxel size (µm) from a MetaImage header, with the unit assumption made explicit."""
    value = header.get("ElementSpacing", header.get("ElementSize"))
    if not value:
        return None, "unknown", []
    sp = [float(v) for v in value.split()]
    notes = [f"anisotropic spacing {sp}; using the x spacing"] if len(set(np.round(sp, 9))) > 1 else []
    s = sp[0]
    # MetaImage has no unit field. ITK/3D Slicer write mm; Fiji writes its own unit
    # (usually µm). Micro-CT voxels are 0.1-100 µm, so values below 0.5 must be mm.
    if s < 0.5:
        return s * 1e3, "MetaImage ElementSpacing (assumed mm)", notes
    return s, "MetaImage ElementSpacing (assumed µm)", notes


def probe_voxel_size(path: str | Path) -> tuple[float | None, str]:
    """Voxel size (µm) from metadata without loading the image data."""
    path = Path(path)
    if path.is_dir():
        found = read_skyscan_voxel_size(path)
        return (found[0], f"SkyScan log ({found[1]})") if found else (None, "unknown")
    ext = path.suffix.lower()
    if ext in (".tif", ".tiff"):
        import tifffile

        with tifffile.TiffFile(path) as tf:
            vs = _imagej_voxel_size(tf)
        return (vs, "ImageJ TIFF metadata") if vs else (None, "unknown")
    if ext in (".mhd", ".mha"):
        vs, src, _ = _mhd_spacing_um(_parse_mhd(path)[0])
        return vs, src
    return None, "unknown"


def _raw_reader(path: Path, shape: Sequence[int] | None, dtype: str | None,
                big_endian: bool, header_bytes: int) -> _Reader:
    if shape is None or dtype is None:
        raise ValueError("Raw volumes need --raw-shape Z Y X and --raw-dtype (e.g. uint16)")
    shape = tuple(int(s) for s in shape)
    dt = np.dtype(dtype).newbyteorder(">" if big_endian else "<")
    need = int(np.prod(shape)) * dt.itemsize + header_bytes
    have = path.stat().st_size
    if have < need:
        raise ValueError(
            f"{path.name}: file has {have} bytes but shape {shape} x {dt} needs {need}; "
            "check --raw-shape (order Z Y X), --raw-dtype and --raw-header-bytes"
        )
    mm = np.memmap(path, dtype=dt, mode="r", offset=header_bytes, shape=shape)
    return _Reader(shape[0], lambda i: np.asarray(mm[i]))


def _npy_reader(path: Path) -> _Reader:
    arr = np.load(path, mmap_mode="r")
    if arr.ndim != 3:
        raise ValueError(f"{path.name}: expected a 3D array, got shape {arr.shape}")
    return _Reader(arr.shape[0], lambda i: np.asarray(arr[i]))


# ----------------------------------------------------------------------------- assembly

def _norm_range(a, b, n: int, name: str) -> tuple[int, int]:
    a = 0 if a is None else int(a)
    b = n if b is None else int(b)
    a, b = (a + n if a < 0 else a), (b + n if b < 0 else b)
    a, b = max(0, a), min(n, b)
    if b <= a:
        raise ValueError(f"Empty crop range along {name}: [{a}, {b})")
    return a, b


class _Grid:
    """Crop and binning applied to per-slice reads: slice k of the analysis volume.

    Used both to assemble a whole volume (:func:`load_volume`) and to read slabs on demand
    (:class:`VolumeSource`), so the two give identical values.
    """

    def __init__(self, reader: _Reader, crop: Sequence | None, bin_factor: int):
        first = reader.get(0)
        self.reader = reader
        self.ny_full, self.nx_full = first.shape
        crop = list(crop) if crop is not None else [None] * 6
        if len(crop) != 6:
            raise ValueError("crop must be [z0, z1, y0, y1, x0, x1]")
        self.z0, self.z1 = _norm_range(crop[0], crop[1], reader.n, "z")
        self.y0, self.y1 = _norm_range(crop[2], crop[3], self.ny_full, "y")
        self.x0, self.x1 = _norm_range(crop[4], crop[5], self.nx_full, "x")
        b = int(bin_factor)
        if b < 1:
            raise ValueError("bin_factor must be >= 1")
        self.b = b
        nz, ny, nx = (self.z1 - self.z0) // b, (self.y1 - self.y0) // b, (self.x1 - self.x0) // b
        if min(nz, ny, nx) < 1:
            raise ValueError("Volume is empty after cropping/binning")
        self.shape = (nz, ny, nx)
        self.dtype = first.dtype.newbyteorder("=") if b == 1 else np.dtype(np.float32)  # native byte order
        self.source_shape = (reader.n, self.ny_full, self.nx_full)
        self.crop_used = [self.z0, self.z1, self.y0, self.y1, self.x0, self.x1]

    def _get(self, z: int) -> np.ndarray:
        s = self.reader.get(z)
        if s.shape != (self.ny_full, self.nx_full):
            raise ValueError(f"Slice {z} has shape {s.shape}, expected {(self.ny_full, self.nx_full)}")
        return s

    def slice(self, k: int, out: np.ndarray | None = None) -> np.ndarray:
        nz, ny, nx = self.shape
        if out is None:
            out = np.empty((ny, nx), self.dtype)
        b = self.b
        if b == 1:
            out[...] = self._get(self.z0 + k)[self.y0:self.y1, self.x0:self.x1]
            return out
        acc = np.zeros((ny, nx), np.float64)
        for j in range(b):
            s = self._get(self.z0 + k * b + j)[self.y0:self.y0 + ny * b, self.x0:self.x0 + nx * b]
            acc += s.reshape(ny, b, nx, b).sum(axis=(1, 3), dtype=np.float64)
        out[...] = acc / b**3
        return out


def _assemble(reader: _Reader, crop: Sequence | None, bin_factor: int):
    grid = _Grid(reader, crop, bin_factor)
    nz = grid.shape[0]
    out = np.empty(grid.shape, dtype=grid.dtype)
    report = max(1, nz // 10)
    for k in range(nz):
        grid.slice(k, out[k])
        if k % report == 0:
            log.debug("%s slice %d/%d", "loaded" if grid.b == 1 else "binned", k + 1, nz)
    return out, grid.source_shape, grid.crop_used


def open_reader(path: str | Path, *, pattern: str | None = None, raw_shape: Sequence[int] | None = None,
                raw_dtype: str | None = None, raw_big_endian: bool = False, raw_header_bytes: int = 0) -> _Reader:
    """Per-slice reader for any supported input (folder of slices or volume file)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    if path.is_dir():
        return _folder_reader(path, pattern)
    ext = path.suffix.lower()
    if ext in (".tif", ".tiff"):
        return _tiff_reader(path)
    if ext in (".mhd", ".mha"):
        return _mhd_reader(path)
    if ext in (".raw", ".vol", ".bin"):
        return _raw_reader(path, raw_shape, raw_dtype, raw_big_endian, raw_header_bytes)
    if ext == ".npy":
        return _npy_reader(path)
    raise ValueError(f"Unsupported input '{path.name}'. Give a folder of slices or a "
                     ".tif/.mhd/.mha/.raw/.npy volume.")


def _make_meta(path: Path, reader: _Reader, source_shape, crop_used, bin_factor: int,
               voxel_size_um: float | None, shape, dtype) -> VolumeMeta:
    meta = VolumeMeta(source=str(path), source_shape=source_shape, crop=crop_used,
                      bin_factor=int(bin_factor), notes=reader.notes)
    found = reader.voxel_size_um
    if voxel_size_um is not None:
        meta.voxel_size_um, meta.voxel_size_source = float(voxel_size_um), "user"
        if found and abs(found - voxel_size_um) / found > 0.01:
            log.warning("Voxel size given (%.4g µm) differs from %s (%.4g µm); using the given value",
                        voxel_size_um, reader.voxel_size_source, found)
    elif found:
        meta.voxel_size_um, meta.voxel_size_source = float(found), reader.voxel_size_source
    if meta.voxel_size_um is not None and bin_factor > 1:
        meta.voxel_size_um *= bin_factor
        meta.voxel_size_source += f", x{bin_factor} binning"
    meta.shape = tuple(int(s) for s in shape)
    meta.dtype = str(dtype)
    return meta


def load_volume(
    path: str | Path,
    *,
    voxel_size_um: float | None = None,
    crop: Sequence | None = None,
    bin_factor: int = 1,
    pattern: str | None = None,
    raw_shape: Sequence[int] | None = None,
    raw_dtype: str | None = None,
    raw_big_endian: bool = False,
    raw_header_bytes: int = 0,
) -> tuple[np.ndarray, VolumeMeta]:
    """Load a reconstructed micro-CT volume as a (z, y, x) array.

    Parameters
    ----------
    path : folder of slices or a volume file (.tif/.tiff, .mhd/.mha, .raw/.vol, .npy)
    voxel_size_um : overrides any voxel size found in metadata
    crop : [z0, z1, y0, y1, x0, x1] in source voxels (end exclusive, None = to the end)
    bin_factor : average-pool b x b x b blocks (reduces memory b^3-fold)

    Returns
    -------
    volume, meta : the array (source dtype, or float32 if binned) and a VolumeMeta.
    """
    path = Path(path)
    reader = open_reader(path, pattern=pattern, raw_shape=raw_shape, raw_dtype=raw_dtype,
                         raw_big_endian=raw_big_endian, raw_header_bytes=raw_header_bytes)
    try:
        vol, source_shape, crop_used = _assemble(reader, crop, bin_factor)
    finally:
        reader.close()
    meta = _make_meta(path, reader, source_shape, crop_used, bin_factor, voxel_size_um, vol.shape, vol.dtype)
    log.info("Loaded %s: shape %s, %s, voxel size %s (%s)", path.name, meta.shape, meta.dtype,
             f"{meta.voxel_size_um:.4g} µm" if meta.voxel_size_um else "unknown", meta.voxel_size_source)
    return vol, meta


class VolumeSource:
    """Slab access to a scan without loading it: ``read(z0, z1)`` returns planes of the
    analysis volume (crop and binning applied), identical to the same planes of
    :func:`load_volume`'s array. Used by the low-memory pipeline."""

    def __init__(self, path: str | Path, *, voxel_size_um: float | None = None, crop: Sequence | None = None,
                 bin_factor: int = 1, pattern: str | None = None, raw_shape: Sequence[int] | None = None,
                 raw_dtype: str | None = None, raw_big_endian: bool = False, raw_header_bytes: int = 0):
        path = Path(path)
        self.reader = open_reader(path, pattern=pattern, raw_shape=raw_shape, raw_dtype=raw_dtype,
                                  raw_big_endian=raw_big_endian, raw_header_bytes=raw_header_bytes)
        try:
            self.grid = _Grid(self.reader, crop, bin_factor)
        except Exception:
            self.reader.close()
            raise
        self.shape = self.grid.shape
        self.dtype = self.grid.dtype
        self.meta = _make_meta(path, self.reader, self.grid.source_shape, self.grid.crop_used, bin_factor,
                               voxel_size_um, self.shape, self.dtype)

    def read(self, z0: int, z1: int) -> np.ndarray:
        out = np.empty((z1 - z0,) + self.shape[1:], self.dtype)
        for k in range(z0, z1):
            self.grid.slice(k, out[k - z0])
        return out

    def close(self) -> None:
        self.reader.close()


class ArraySource:
    """``VolumeSource`` interface over an array already in memory (tests, notebooks)."""

    def __init__(self, arr: np.ndarray, meta: "VolumeMeta | None" = None):
        self.arr = arr
        self.shape = tuple(int(s) for s in arr.shape)
        self.dtype = arr.dtype
        self.meta = meta

    def read(self, z0: int, z1: int) -> np.ndarray:
        return np.array(self.arr[z0:z1])

    def close(self) -> None:
        pass


# ----------------------------------------------------------------------------- writing

def save_tiff_stack(path: str | Path, vol: np.ndarray, voxel_size_um: float | None = None) -> Path:
    """Write a volume as an ImageJ-compatible multi-page TIFF (opens calibrated in Fiji).

    Booleans are written as 0/255 uint8; integer labels as uint16 (or float32 if
    they exceed 65535, since ImageJ cannot read 32-bit integer TIFFs).
    """
    import tifffile

    path = Path(path)
    if not isinstance(vol, np.ndarray) and hasattr(vol, "read"):  # slab-readable mask (low-memory mode)
        metadata = {"axes": "ZYX"}
        kwargs = {}
        if voxel_size_um:
            metadata.update(spacing=float(voxel_size_um), unit="um")
            kwargs["resolution"] = (1.0 / voxel_size_um, 1.0 / voxel_size_um)

        def pages():
            for z in range(vol.shape[0]):
                yield vol.read(z, z + 1)[0].astype(np.uint8) * np.uint8(255)

        tifffile.imwrite(path, data=pages(), shape=tuple(vol.shape), dtype=np.uint8, imagej=True,
                         metadata=metadata, **kwargs)
        return path
    arr = vol
    if arr.dtype == bool:
        arr = arr.astype(np.uint8) * np.uint8(255)
    elif arr.dtype.kind in "iu" and arr.dtype not in (np.uint8, np.uint16):
        arr = arr.astype(np.uint16 if arr.max() < 65536 and arr.min() >= 0 else np.float32)
    elif arr.dtype.kind == "f" and arr.dtype != np.float32:
        arr = arr.astype(np.float32)
    metadata = {"axes": "ZYX"}
    kwargs = {}
    if voxel_size_um:
        metadata.update(spacing=float(voxel_size_um), unit="um")
        kwargs["resolution"] = (1.0 / voxel_size_um, 1.0 / voxel_size_um)
    tifffile.imwrite(path, arr, imagej=True, metadata=metadata, **kwargs)
    return path
