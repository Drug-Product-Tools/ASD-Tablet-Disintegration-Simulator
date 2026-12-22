"""Command-line interface: ``tabpore run | batch | demo | config``."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .config import Config, write_default_config
from .segment import THRESHOLD_METHODS, SegmentationError

log = logging.getLogger("tabpore")

# CLI flag -> Config field
_OVERRIDES = ("voxel_size_um", "crop", "bin_factor", "threshold_method", "threshold_value", "pores_are_bright",
              "envelope_mode", "compression_axis", "closing_radius_vox", "closing_radius_um", "min_pore_voxels",
              "shell_exclusion_vox", "shell_exclusion_um",
              "network", "psd", "html", "export_masks", "tablet_mass_mg", "true_density_g_cm3", "denoise",
              "ignore_value", "low_memory", "memory_limit_gb", "workdir", "keep_workdir", "network_method",
              "contact_angle_deg", "viewer_data")


def _add_analysis_options(sp: argparse.ArgumentParser, with_density: bool = True) -> None:
    sp.add_argument("-o", "--out", required=True, type=Path, help="output folder")
    sp.add_argument("-c", "--config", type=Path, help="YAML settings file (see `tabpore config`)")
    g = sp.add_argument_group("input")
    g.add_argument("--voxel-size", type=float, dest="voxel_size_um", metavar="UM",
                   help="voxel size in µm (overrides metadata)")
    g.add_argument("--crop", type=int, nargs=6, metavar=("Z0", "Z1", "Y0", "Y1", "X0", "X1"),
                   help="crop before analysis (source voxels, end exclusive)")
    g.add_argument("--bin", type=int, dest="bin_factor", metavar="B", help="bin B x B x B voxels while loading")
    g.add_argument("--pattern", help="glob for slice files in a folder, e.g. '*_rec*.bmp'")
    g.add_argument("--raw-shape", type=int, nargs=3, metavar=("Z", "Y", "X"), help="shape of a .raw volume")
    g.add_argument("--raw-dtype", help="data type of a .raw volume, e.g. uint16 or float32")
    g.add_argument("--raw-big-endian", action="store_true", help=".raw data is big-endian")
    g.add_argument("--raw-header-bytes", type=int, default=0, help="bytes to skip at the start of a .raw file")
    g = sp.add_argument_group("segmentation")
    g.add_argument("--denoise", choices=("auto", "median", "gaussian", "none"),
                   help="noise filter; auto picks one from the contrast-to-noise ratio")
    g.add_argument("--ignore-value", type=float, metavar="V",
                   help="grey value to ignore (e.g. 0 outside the reconstruction circle)")
    g.add_argument("--threshold", choices=THRESHOLD_METHODS, dest="threshold_method")
    g.add_argument("--threshold-value", type=float, help="grey value for --threshold manual")
    g.add_argument("--pores-bright", action="store_true", default=None, dest="pores_are_bright",
                   help="pores/air are brighter than the solid")
    g.add_argument("--envelope", choices=("auto", "full"), dest="envelope_mode",
                   help="auto: find the tablet in air; full: whole volume is sample (ROI)")
    g.add_argument("--closing-radius-um", type=float, dest="closing_radius_um", metavar="UM",
                   help="envelope closing radius in µm (default 100)")
    g.add_argument("--closing-radius", type=float, dest="closing_radius_vox", metavar="VOX",
                   help="envelope closing radius in voxels (overrides --closing-radius-um)")
    g.add_argument("--min-pore-voxels", type=int)
    g = sp.add_argument_group("memory")
    g.add_argument("--low-memory", choices=("auto", "on", "off"), dest="low_memory",
                   help="process the scan in slabs (same results, a few GB for any scan size); auto = when needed")
    g.add_argument("--memory-limit", type=float, dest="memory_limit_gb", metavar="GB",
                   help="working memory for the slabs in low-memory mode (default 2)")
    g.add_argument("--workdir", help="folder for intermediate volumes in low-memory mode (default <out>/_work)")
    g.add_argument("--keep-work", action="store_true", default=None, dest="keep_workdir",
                   help="keep the intermediate volumes, e.g. the label volume labels.npy")
    g = sp.add_argument_group("analysis")
    g.add_argument("--axis", dest="compression_axis", help="compression axis: auto, 0, 1 or 2")
    g.add_argument("--shell-um", type=float, dest="shell_exclusion_um", metavar="UM",
                   help="outer layer excluded from core porosity, µm (default 100)")
    g.add_argument("--shell", type=float, dest="shell_exclusion_vox", metavar="VOX",
                   help="outer layer excluded from core porosity, voxels (overrides --shell-um)")
    g.add_argument("--no-network", action="store_false", default=None, dest="network")
    g.add_argument("--network-method", choices=("streams", "snow"),
                   help="streams: channels along the pore centrelines (default); snow: pore bodies and throats")
    g.add_argument("--contact-angle", type=float, dest="contact_angle_deg", metavar="DEG",
                   help="liquid contact angle for the illustrative water model (default 0, perfect wetting)")
    g.add_argument("--no-psd", action="store_false", default=None, dest="psd")
    g.add_argument("--no-html", action="store_false", default=None, dest="html")
    g.add_argument("--export-masks", action="store_true", default=None)
    g.add_argument("--viewer-data", action="store_true", default=None,
                   help="also write viewer/ so the results open in the tabpore app (tabpore app --open OUT)")
    if with_density:
        g.add_argument("--mass-mg", type=float, dest="tablet_mass_mg", help="tablet mass (mg)")
        g.add_argument("--true-density", type=float, dest="true_density_g_cm3", help="true density (g/cm³)")
    sp.add_argument("-v", "--verbose", action="count", default=0)
    sp.add_argument("-q", "--quiet", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tabpore",
                                description="Tablet porosity and 3D pore networks from micro-CT scans.")
    p.add_argument("--version", action="version", version=f"tabpore {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="analyse one scan")
    r.add_argument("input", type=Path, help="folder of slices, or .tif/.mhd/.mha/.raw/.npy volume")
    _add_analysis_options(r)

    b = sub.add_parser("batch", help="analyse several scans into one summary table")
    b.add_argument("inputs", type=Path, nargs="+", help="scan folders or volume files")
    b.add_argument("--samples", type=Path, help="CSV: sample, tablet_mass_mg, true_density_g_cm3")
    _add_analysis_options(b, with_density=False)

    d = sub.add_parser("demo", help="analyse a synthetic tablet with known porosity")
    d.add_argument("-o", "--out", type=Path, default=Path("tabpore_demo"))
    d.add_argument("--size", choices=("tiny", "small", "medium"), default="small")
    d.add_argument("--porosity", type=float, default=0.10, help="target porosity of the phantom (0-1)")
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--no-network", action="store_false", default=True, dest="network")
    d.add_argument("-v", "--verbose", action="count", default=0)
    d.add_argument("-q", "--quiet", action="store_true")

    c = sub.add_parser("config", help="write the default settings file")
    c.add_argument("-o", "--out", type=Path, default=Path("tabpore.yaml"))

    a = sub.add_parser("app", help="open the tabpore app in your web browser (runs on this computer only)")
    a.add_argument("--port", type=int, default=8765, help="port on 127.0.0.1 (default 8765; the next free one is used)")
    a.add_argument("--workspace", type=Path, help="folder for uploads and results (default ~/tabpore-app)")
    a.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    a.add_argument("--open", type=Path, dest="open_run", metavar="RESULTS",
                   help="add a results folder made with `tabpore run --viewer-data` to the app")
    a.add_argument("-v", "--verbose", action="count", default=0)
    a.add_argument("-q", "--quiet", action="store_true")
    return p


def _setup_logging(args) -> None:
    level = logging.WARNING if getattr(args, "quiet", False) else (
        logging.DEBUG if getattr(args, "verbose", 0) > 1 else logging.INFO)
    logging.basicConfig(format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S", level=level)
    logging.getLogger("tabpore").setLevel(level)
    logging.getLogger("porespy").setLevel(logging.WARNING)  # its per-chunk progress messages


def _config(args) -> Config:
    cfg = Config.from_yaml(args.config) if getattr(args, "config", None) else Config()
    overrides = {k: getattr(args, k, None) for k in _OVERRIDES}
    return cfg.updated(**overrides)


def _load_kwargs(args) -> dict:
    return dict(pattern=args.pattern, raw_shape=args.raw_shape, raw_dtype=args.raw_dtype,
                raw_big_endian=args.raw_big_endian, raw_header_bytes=args.raw_header_bytes)


def _need_voxel_size(input_path: Path, cfg: Config) -> None:
    """Stop early with a clear message if no voxel size is given or found in metadata."""
    if cfg.voxel_size_um is not None:
        return
    from .io import probe_voxel_size

    if not input_path.exists():
        raise FileNotFoundError(input_path)
    if probe_voxel_size(input_path)[0] is None:
        raise ValueError(f"No voxel size found in the metadata of {input_path.name}. Pass --voxel-size "
                         "(µm), or --voxel-size 1 to work in voxel units.")


def cmd_run(args) -> int:
    from .pipeline import run, summary_lines

    cfg = _config(args)
    _need_voxel_size(args.input, cfg)
    sample = args.input.name if args.input.is_dir() else args.input.stem
    res = run(args.input, args.out, cfg, sample=sample, **_load_kwargs(args))
    print("\n".join(summary_lines(res, sample)))
    for w in res.warnings:
        print(f"  WARNING: {w}")
    print(f"Outputs written to {args.out}")
    return 0


def cmd_batch(args) -> int:
    from .pipeline import batch

    cfg = _config(args)
    df = batch(args.inputs, args.out, cfg, args.samples, **_load_kwargs(args))
    cols = [c for c in ("sample", "porosity.total_percent", "porosity.core_percent", "porosity.open_percent",
                        "porosity.closed_percent", "error") if c in df.columns]
    print(df[cols].to_string(index=False))
    print(f"Summary table: {args.out / 'batch_summary.csv'}")
    return 0 if "error" not in df.columns or df["error"].isna().all() else 1


def cmd_demo(args) -> int:
    from ._utils import edt
    from .io import save_tiff_stack
    from .pipeline import run, summary_lines
    from .porosity import open_pore_mask
    from .synthetic import make_tablet_phantom

    args.out.mkdir(parents=True, exist_ok=True)
    ph = make_tablet_phantom(args.size, porosity=args.porosity, seed=args.seed)
    scan = save_tiff_stack(args.out / "phantom_scan.tif", ph.volume, ph.voxel_size_um)
    log.info("Synthetic scan written to %s (true porosity %.2f %%)", scan, ph.porosity_percent)
    cfg = Config(network=args.network)
    res = run(scan, args.out / "results", cfg, sample="synthetic tablet")

    # ground truth with the same definitions as the pipeline
    depth = edt(ph.envelope)
    core = depth > cfg.shell_vox(ph.voxel_size_um)
    true_open = open_pore_mask(ph.pores, ~ph.envelope, cfg.connectivity)
    n_env = ph.envelope.sum()
    truth = {
        "total_percent": ph.porosity_percent,
        "core_percent": 100.0 * (ph.pores & core).sum() / core.sum(),
        "open_percent": 100.0 * true_open.sum() / n_env,
        "closed_percent": 100.0 * (ph.pores & ~true_open).sum() / n_env,
        "envelope_voxels": int(n_env),
    }
    est = res.porosity
    rows = [(k, truth[k], est[k]) for k in ("total_percent", "core_percent", "open_percent", "closed_percent")]
    rows.append(("envelope_voxels", truth["envelope_voxels"], est["envelope_voxels"]))
    print("\n".join(summary_lines(res, "synthetic tablet")))
    print("\nGround truth vs estimate")
    print(f"  {'metric':18s} {'truth':>10s} {'estimate':>10s} {'difference':>11s}")
    for k, t, e in rows:
        print(f"  {k:18s} {t:10.2f} {e:10.2f} {e - t:+11.2f}")
    (args.out / "demo_validation.json").write_text(json.dumps(
        {"phantom": ph.params, "truth": truth, "estimate": {k: est[k] for k in truth}}, indent=2, default=float))
    print(f"\nOutputs written to {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "config":
        path = write_default_config(args.out)
        print(f"Default settings written to {path}")
        return 0
    _setup_logging(args)
    if args.command == "app":
        from .app.server import serve

        return serve(port=args.port, workspace=args.workspace, open_browser=not args.no_browser,
                     open_run=args.open_run)
    try:
        return {"run": cmd_run, "batch": cmd_batch, "demo": cmd_demo}[args.command](args)
    except (SegmentationError, ValueError, FileNotFoundError) as exc:
        if getattr(args, "verbose", 0):
            raise
        print(f"error: {exc}", file=sys.stderr)
        return 1


def app_main() -> int:
    """``tabpore-app``: the same as ``tabpore app``."""
    return main(["app", *sys.argv[1:]])


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
