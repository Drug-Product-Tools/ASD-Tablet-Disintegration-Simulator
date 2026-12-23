"""3D simulation exporters for ASD Tablet Disintegration Simulator.

Exports full 3D/4D voxel CA simulation trajectories to standard scientific formats:
- ParaView / 3D Slicer: XML VTK ImageData time-series (``paraview/simulation.pvd`` + ``frame_XX.vti``)
  with true physical µm voxel spacing and cell-centered ``ca_state``, ``psd_phase``, and ``ct_label``.
- ImageJ / Fiji / Avizo: 4D hyperstack TIFF (``imagej/ca_states_4d_tzyx.tif``) + 3D CT & phase TIFFs.
- Python / MATLAB: NumPy ``.npy`` volumes + CSV tables (``kinetics.csv``, ``bottlenecks.csv``,
  ``formulation.csv``) + full ``summary.json``.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import struct
import zipfile
from pathlib import Path
from typing import Any

import numpy as np


def reconstruct_4d_volumes(result: dict[str, Any]) -> dict[str, Any]:
    """Decode compact ``result['ca_3d']`` base64 arrays into dense 3D/4D uint8 NumPy grids."""
    ca = result.get("ca_3d")
    if not ca:
        raise ValueError("Simulation result does not contain 'ca_3d' voxel frames")

    nz, ny, nx = (int(v) for v in ca["shape_zyx"])
    n = int(ca["n_voxels"])
    coords = np.frombuffer(base64.b64decode(ca["coords_b64"]), dtype=np.uint8).reshape((n, 3))
    zz, yy, xx = coords[:, 0], coords[:, 1], coords[:, 2]

    phases = np.zeros((nz, ny, nx), dtype=np.uint8)
    ph_vec = np.frombuffer(base64.b64decode(ca["phases_b64"]), dtype=np.uint8)
    phases[zz, yy, xx] = ph_vec

    ct_labels = np.zeros((nz, ny, nx), dtype=np.uint8)
    if ca.get("ct_labels_b64"):
        ct_vec = np.frombuffer(base64.b64decode(ca["ct_labels_b64"]), dtype=np.uint8)
        ct_labels[zz, yy, xx] = ct_vec
    else:
        ct_labels[zz, yy, xx] = np.where(ph_vec == 0, 2, np.where(ph_vec == 1, 3, 1)).astype(np.uint8)

    frames = ca.get("frames") or []
    n_t = len(frames)
    ca_states = np.zeros((n_t, nz, ny, nx), dtype=np.uint8)
    frame_times_s: list[float] = []
    for ti, fr in enumerate(frames):
        st_vec = np.frombuffer(base64.b64decode(fr["states_b64"]), dtype=np.uint8)
        ca_states[ti, zz, yy, xx] = st_vec
        frame_times_s.append(float(fr["t_s"]))

    sp_ca = ca.get("spacing_xyz_um")
    if isinstance(sp_ca, list) and len(sp_ca) == 3 and all(float(x) > 0 for x in sp_ca):
        dx_um, dy_um, dz_um = (float(sp_ca[0]), float(sp_ca[1]), float(sp_ca[2]))
    else:
        s = result.get("structure") or {}
        diam_um = max(1000.0, float(s.get("diameter_mm") or 10.0) * 1000.0)
        thick_um = max(500.0, float(s.get("thickness_mm") or 3.5) * 1000.0)
        dx_um = diam_um / max(nx - 2, 1)
        dy_um = diam_um / max(ny - 2, 1)
        dz_um = thick_um / max(nz - 2, 1)

    return {
        "shape_zyx": (nz, ny, nx),
        "spacing_xyz_um": (round(dx_um, 2), round(dy_um, 2), round(dz_um, 2)),
        "ct_labels": ct_labels,
        "psd_phases": phases,
        "ca_states": ca_states,
        "frame_times_s": frame_times_s,
    }


def _vti_data_array_xml(name: str, arr_zyx: np.ndarray) -> str:
    """Encode a 3D uint8 (Z, Y, X) array as a VTK XML inline binary DataArray (header_type=UInt32)."""
    raw = np.ascontiguousarray(arr_zyx, dtype=np.uint8).tobytes(order="C")
    header = struct.pack("<I", len(raw))
    b64 = base64.b64encode(header + raw).decode("ascii")
    return (
        f'        <DataArray type="UInt8" Name="{name}" format="binary">\n'
        f"          {b64}\n"
        f"        </DataArray>"
    )


def write_vti_bytes(
    cell_arrays_zyx: dict[str, np.ndarray],
    spacing_xyz_um: tuple[float, float, float],
) -> bytes:
    """Write a standards-compliant VTK XML ImageData (``.vti``) file with cell-centered voxel scalars."""
    first = next(iter(cell_arrays_zyx.values()))
    nz, ny, nx = first.shape
    dx, dy, dz = spacing_xyz_um
    blocks = "\n".join(_vti_data_array_xml(k, v) for k, v in cell_arrays_zyx.items())
    xml = (
        '<?xml version="1.0"?>\n'
        '<VTKFile type="ImageData" version="0.1" byte_order="LittleEndian" header_type="UInt32">\n'
        f'  <ImageData WholeExtent="0 {nx} 0 {ny} 0 {nz}" Origin="0 0 0" Spacing="{dx} {dy} {dz}">\n'
        f'    <Piece Extent="0 {nx} 0 {ny} 0 {nz}">\n'
        '      <CellData Scalars="ca_state">\n'
        f"{blocks}\n"
        "      </CellData>\n"
        "    </Piece>\n"
        "  </ImageData>\n"
        "</VTKFile>\n"
    )
    return xml.encode("utf-8")


def write_pvd_xml(frame_entries: list[tuple[float, str]]) -> bytes:
    """Write a ParaView Data (``.pvd``) XML collection indexing all 3D ``.vti`` timestep files."""
    lines = [
        '<?xml version="1.0"?>',
        '<VTKFile type="Collection" version="0.1" byte_order="LittleEndian">',
        "  <Collection>",
    ]
    for t_s, rel_file in frame_entries:
        lines.append(f'    <DataSet timestep="{t_s:.2f}" group="" part="0" file="{rel_file}"/>')
    lines.extend(["  </Collection>", "</VTKFile>", ""])
    return "\n".join(lines).encode("utf-8")


def _csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _npy_bytes(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, arr)
    return buf.getvalue()


def _tiff_bytes(arr: np.ndarray, *, axes: str, spacing_xyz_um: tuple[float, float, float]) -> bytes:
    import tifffile

    buf = io.BytesIO()
    dx, dy, dz = spacing_xyz_um
    tifffile.imwrite(
        buf,
        np.ascontiguousarray(arr, dtype=np.uint8),
        compression="zlib",
        imagej=True,
        resolution=(1.0 / max(dx, 1e-6), 1.0 / max(dy, 1e-6)),
        metadata={"axes": axes, "spacing": float(dz), "unit": "um"},
    )
    return buf.getvalue()


def _readme_txt(result: dict[str, Any], vols: dict[str, Any]) -> bytes:
    nz, ny, nx = vols["shape_zyx"]
    dx, dy, dz = vols["spacing_xyz_um"]
    pt = result.get("predicted_time") or {}
    reg = result.get("regime") or {}
    txt = f"""ASD Tablet Disintegration Simulator — 3D Simulation Export Bundle
==================================================================

CT Source     : {(result.get("structure") or {}).get("source_label", "Micro-CT")} ({result.get("ct_origin", "ct")})
Grid (Z,Y,X)  : {nz} x {ny} x {nx} voxels
Spacing (µm)  : dx={dx}, dy={dy}, dz={dz} µm
Time frames   : {len(vols["frame_times_s"])} snapshots (0 s -> {vols["frame_times_s"][-1] if vols["frame_times_s"] else 0:.1f} s)
Regime        : {reg.get("label", "—")}
Predicted t   : {pt.get("median_min", "—")} min ({pt.get("low_min", "—")}–{pt.get("high_min", "—")} min, uncalibrated)

1. ParaView / 3D Slicer (Animated 3D Voxel Time-Series)
-------------------------------------------------------
Open `paraview/simulation.pvd` in ParaView and click Apply, then Play.
Apply a Threshold filter on `ca_state` >= 1 (or `ct_label` >= 1) to hide exterior air,
and color by `ca_state`, `psd_phase`, or `ct_label`.

2. ImageJ / Fiji / Avizo (4D Hyperstack TIFF)
---------------------------------------------
Drag `imagej/ca_states_4d_tzyx.tif`, `imagej/ct_labels_zyx.tif`, or `imagej/psd_phases_zyx.tif`
directly into Fiji/ImageJ. Physical voxel spacing (µm) is stored in the ImageJ TIFF metadata.

3. Python / MATLAB (NumPy arrays & CSV tables)
----------------------------------------------
Load `numpy/ca_states_tzyx.npy` (T, Z, Y, X), `numpy/ct_labels_zyx.npy`, `numpy/psd_phases_zyx.npy`,
and `numpy/frame_times_s.npy`.

Voxel Code Legend
-----------------
ct_label:
  0 = exterior air
  1 = CT solid matrix
  2 = CT open (surface-connected) pore
  3 = CT closed (isolated) pore

psd_phase:
  0 = open pore / exterior
  1 = closed pore
  2 = ASD polymer (resolved domain)
  3 = insoluble filler (resolved)
  4 = soluble filler (resolved)
  5 = superdisintegrant (resolved)
  6 = kosmotropic salt (resolved)
  7 = effervescent salt (resolved)
  8 = chaotropic salt (resolved)
  9 = lubricant (resolved)
 10 = sub-voxel PSD homogeneous blend matrix

ca_state (time-varying):
  0 = exterior air
  1 = dry solid
  2 = wetted solid
  3 = hydrated polymer gel
  4 = swelling disintegrant
  5 = open pore
  6 = gel-blocked pore
  7 = detached solid fragment
"""
    return txt.encode("utf-8")


def build_3d_export_zip(result: dict[str, Any], *, payload: dict[str, Any] | None = None) -> bytes:
    """Package the full 3D/4D micro-CT disintegration simulation into an in-memory ``.zip`` archive."""
    vols = reconstruct_4d_volumes(result)
    ct = vols["ct_labels"]
    ph = vols["psd_phases"]
    states_4d = vols["ca_states"]
    times = vols["frame_times_s"]
    sp = vols["spacing_xyz_um"]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("README_EXPORT.txt", _readme_txt(result, vols))

        # 1. ParaView / 3D Slicer XML ImageData time-series (.pvd + .vti)
        pvd_entries: list[tuple[float, str]] = []
        for ti, t_s in enumerate(times):
            fname = f"frame_{ti:02d}.vti"
            vti_bytes = write_vti_bytes(
                {"ca_state": states_4d[ti], "psd_phase": ph, "ct_label": ct},
                sp,
            )
            zf.writestr(f"paraview/{fname}", vti_bytes)
            pvd_entries.append((t_s, fname))
        zf.writestr("paraview/simulation.pvd", write_pvd_xml(pvd_entries))

        # 2. ImageJ / Fiji / Avizo 4D & 3D compressed TIFF stacks
        zf.writestr("imagej/ct_labels_zyx.tif", _tiff_bytes(ct, axes="ZYX", spacing_xyz_um=sp))
        zf.writestr("imagej/psd_phases_zyx.tif", _tiff_bytes(ph, axes="ZYX", spacing_xyz_um=sp))
        zf.writestr("imagej/ca_states_4d_tzyx.tif", _tiff_bytes(states_4d, axes="TZYX", spacing_xyz_um=sp))

        # 3. NumPy arrays for Python / MATLAB
        zf.writestr("numpy/ct_labels_zyx.npy", _npy_bytes(ct))
        zf.writestr("numpy/psd_phases_zyx.npy", _npy_bytes(ph))
        zf.writestr("numpy/ca_states_tzyx.npy", _npy_bytes(states_4d))
        zf.writestr("numpy/frame_times_s.npy", _npy_bytes(np.asarray(times, dtype=np.float32)))

        # 4. Tabular CSVs (kinetics, bottlenecks, formulation)
        kin = result.get("kinetics") or {}
        t_arr = kin.get("t_s") or []
        wu = kin.get("water_uptake_pct") or []
        gb = kin.get("gel_blocked_pct") or []
        df = kin.get("disintegrant_force_pct") or []
        dm = kin.get("disintegrated_mass_pct") or []
        mf = kin.get("max_fragment_mm") or []
        k_rows = [
            [
                t_arr[i],
                wu[i] if i < len(wu) else "",
                gb[i] if i < len(gb) else "",
                df[i] if i < len(df) else "",
                dm[i] if i < len(dm) else "",
                mf[i] if i < len(mf) else "",
            ]
            for i in range(len(t_arr))
        ]
        zf.writestr(
            "tables/kinetics.csv",
            _csv_bytes(
                ["time_s", "water_uptake_pct", "gel_blocked_pct", "disintegrant_force_pct", "disintegrated_mass_pct", "max_fragment_mm"],
                k_rows,
            ),
        )

        b_rows = [
            [i + 1, b.get("id"), b.get("title"), b.get("share_pct"), b.get("knockout_saving_s"), b.get("description")]
            for i, b in enumerate(result.get("bottlenecks") or [])
        ]
        zf.writestr(
            "tables/bottlenecks.csv",
            _csv_bytes(["rank", "id", "mechanism", "share_pct", "knockout_saving_s", "description"], b_rows),
        )

        f_rows = [
            [
                c.get("name"),
                c.get("role"),
                c.get("weight_pct"),
                c.get("true_density_g_cm3"),
                c.get("volume_pct"),
                c.get("d10_um"),
                c.get("d50_um"),
                c.get("d90_um"),
                c.get("f_resolved"),
                c.get("f_subvoxel"),
                c.get("psd_source"),
            ]
            for c in (result.get("effective_formulation") or [])
        ]
        zf.writestr(
            "tables/formulation.csv",
            _csv_bytes(
                ["name", "role", "weight_pct", "true_density_g_cm3", "volume_pct", "d10_um", "d50_um", "d90_um", "f_resolved", "f_subvoxel", "psd_source"],
                f_rows,
            ),
        )

        # 5. Complete JSON summary (excluding redundant giant base64 blob)
        summary = {k: v for k, v in result.items() if k != "ca_3d"}
        summary["export_3d"] = {
            "shape_zyx": list(vols["shape_zyx"]),
            "spacing_xyz_um": list(sp),
            "n_frames": len(times),
            "frame_times_s": times,
        }
        if payload is not None:
            summary["input_payload"] = payload
        zf.writestr("summary.json", json.dumps(summary, indent=2).encode("utf-8"))

    return buf.getvalue()


def export_3d_bundle(result: dict[str, Any], out_zip: str | Path, *, payload: dict[str, Any] | None = None) -> Path:
    """Write the 3D simulation export bundle ``.zip`` to ``out_zip``."""
    p = Path(out_zip)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(build_3d_export_zip(result, payload=payload))
    return p
