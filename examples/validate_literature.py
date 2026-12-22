"""Re-run tabpore's check against Ghanizadeh Tabriz et al. 2023 (Pharmaceutics 15, 2230) on their public scans.

Download the 25 % and 40 % (or 55 %) laser files from doi:10.5281/zenodo.8284414 and run:

    python examples/validate_literature.py SCAN_A.tif 108 SCAN_B.tif 110 -o validation

Each scan is followed by the first slice to keep (7 slices above the gap between the sample holder and the
tablet). Each scan goes through the whole pipeline at its native 10 µm in low-memory mode, then the result is
compared with the authors' values (their spreadsheet in the Zenodo record). On 2 cores each scan takes about
15 minutes with the pore-size distribution and the channel network. --variants adds total porosity with no
noise filter and with the median filter (segmentation only, a few minutes each).
"""
import argparse
import json
import shutil
import time
from pathlib import Path

import numpy as np

from tabpore.config import Config
from tabpore.lowmem import DiskArray, label_slabs
from tabpore.pipeline import run

# Ghanizadeh Tabriz et al. 2023, SLS-3DP_OLK-CorrectRes.xlsx in the Zenodo record: one row per laser power.
# The record's 40 % and 55 % files hold identical voxel data, so scan B is compared with both rows.
AUTHORS = {
    "25 %": {"envelope_mm3": 466.05, "total_pct": 28.37, "open_pct": 21.82, "closed_pct": 6.56, "n_closed_ge9": 594035},
    "40 %": {"envelope_mm3": 449.76, "total_pct": 21.98, "open_pct": 15.07, "closed_pct": 6.91, "n_closed_ge9": 537212},
    "55 %": {"envelope_mm3": 449.25, "total_pct": 22.08, "open_pct": 15.11, "closed_pct": 6.97, "n_closed_ge9": 544661},
}
PAIRS = {"A": ["25 %"], "B": ["40 %", "55 %"]}

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("scans", nargs="+", help="pairs of: scan file, first slice to keep")
ap.add_argument("-o", "--out", default="validation", help="output folder (one tabpore result folder per scan)")
ap.add_argument("--variants", action="store_true", help="also total porosity with no filter and with the median")
ap.add_argument("--memory-limit", type=float, default=2.0, help="slab working memory, GB")
args = ap.parse_args()
if len(args.scans) % 2:
    ap.error("give each scan file with its first slice")
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
log = lambda *a: print(time.strftime("%H:%M:%S"), *a, flush=True)
results = {}
for i, (path, z0) in enumerate(zip(args.scans[::2], args.scans[1::2])):
    key = chr(65 + i)
    crop = [int(z0), None, None, None, None, None]
    cfg = Config(voxel_size_um=10, crop=crop, low_memory=True, memory_limit_gb=args.memory_limit, keep_workdir=True)
    log(key, "native 10 µm, low-memory mode:", path)
    res = run(path, out / key, cfg, sample=f"scan {key}")
    lab = DiskArray(res.work.folder / "labels.npy")
    cc = label_slabs(lambda a, b: lab.read(a, b) == 3, lab.shape[0], 64, cfg.connectivity)
    p, g = res.porosity, res.geometry.to_dict(res.voxel_size_um)
    R = {"envelope_mm3": g["envelope_volume_mm3"], "total_pct": p["total_percent"], "open_pct": p["open_percent"],
         "closed_pct": p["closed_percent"], "n_closed_ge9": int((cc.sizes >= 9).sum()),
         "closed_median_voxels_ge9": float(np.median(cc.sizes[cc.sizes >= 9])),
         "sensitivity_pct": [s["porosity_percent"] for s in res.sensitivity], "runtime_s": res.runtime_s,
         "peak_memory_gb": res.memory.get("peak_gb"), "filter": res.preprocessing.get("filter")}
    lab.close()
    shutil.rmtree(res.work.folder, ignore_errors=True)
    if args.variants:
        R["total_pct_by_filter"] = {R["filter"]: R["total_pct"]}
        for f in ("none", "median"):
            r2 = run(path, out / f"{key}_{f}", cfg.updated(denoise=f, psd=False, network=False, figures=False,
                                                          keep_workdir=False), sample=f"scan {key}, {f}")
            R["total_pct_by_filter"][f] = r2.porosity["total_percent"]
    results[key] = R
    (out / "validation.json").write_text(json.dumps(results, indent=1, default=float))

rows = [("Filled tablet volume, mm³", "envelope_mm3", 2), ("Total porosity, %", "total_pct", 2),
        ("Open ↔ macro porosity, %", "open_pct", 2), ("Closed ↔ micro porosity, %", "closed_pct", 2),
        ("Isolated pores ≥ 9 voxels", "n_closed_ge9", 0)]
for key, R in results.items():
    print(f"\nScan {key}")
    print(f"  {'':28s} {'tabpore':>10s} " + " ".join(f"{'authors ' + a:>14s}" for a in PAIRS.get(key, [])))
    for label_, k, d in rows:
        print(f"  {label_:28s} {R[k]:10.{d}f} " + " ".join(f"{AUTHORS[a][k]:14.{d}f}" for a in PAIRS.get(key, [])))
    if "total_pct_by_filter" in R:
        print("  total porosity by filter:", {k: round(v, 2) for k, v in R["total_pct_by_filter"].items()})
    print(f"  run time {R['runtime_s'] / 60:.0f} min, peak memory {R['peak_memory_gb']} GB")
