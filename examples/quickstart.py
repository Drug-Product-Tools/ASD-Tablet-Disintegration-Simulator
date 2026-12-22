"""tabpore from Python: synthetic tablet -> porosity -> pore network -> outputs.

Replace the phantom with your own scan:
    vol, meta = tp.load_volume("path/to/reconstruction_folder", voxel_size_um=5.0)
"""

import tabpore as tp

# 1. a scan: here a synthetic 2-mm minitablet at 10 µm voxels with known porosity
ph = tp.make_tablet_phantom("medium", porosity=0.10, seed=0)
vol, voxel_size = ph.volume, ph.voxel_size_um

# 2. settings (defaults shown in `tabpore config`); change what you need
cfg = tp.Config(threshold_method="otsu", network=True, psd=True)

# 3. analyse
res = tp.analyze(vol, cfg, voxel_size_um=voxel_size)
p = res.porosity
print(f"porosity {p['total_percent']:.2f} % (true {ph.porosity_percent:.2f} %), "
      f"open {p['open_percent']:.2f} %, closed {p['closed_percent']:.2f} %")
print("threshold sensitivity:", [round(s["porosity_percent"], 2) for s in res.sensitivity])

# 4. the channel network (pore centrelines) as tables, with the estimated liquid arrival times
net = res.network
print(net.stats["n_channels"], "channels,", f"{net.stats['total_length_mm']:.1f} mm,",
      f"{net.stats['open_length_percent']:.0f} % in open pores")
print(net.channels[["kind", "open", "length_um", "r_mean_um", "tortuosity", "arrival_first_s"]].head())
print("half of the open pore volume reached after", f"{net.stats['ingress']['t50_s']:.3g} s (model)")

# 5. everything to disk: summary.json, CSVs, QC figures, network files, report.md
tp.save_results(res, "quickstart_results", sample="phantom")
