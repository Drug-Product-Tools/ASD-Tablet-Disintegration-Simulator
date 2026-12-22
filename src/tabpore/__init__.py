"""tabpore: tablet porosity and 3D pore-network analysis from micro-CT scans.

Quick start::

    import tabpore as tp

    vol, meta = tp.load_volume("scan_folder/", voxel_size_um=5.0)
    res = tp.analyze(vol, tp.Config(), meta=meta)
    print(res.porosity["total_percent"])
    tp.save_results(res, "results/tablet01", sample="tablet01")

Whole scans at full resolution without loading them: ``tp.run(path, out, tp.Config(low_memory=True))``.
The app (upload a scan, run it, explore the results in the browser): ``tabpore app`` in a terminal.
"""

__version__ = "0.3.1"

from .config import Config, write_default_config  # noqa: E402
from .io import VolumeMeta, VolumeSource, load_volume, probe_voxel_size, save_tiff_stack  # noqa: E402
from .lowmem import analyze_lowmem  # noqa: E402
from .pipeline import AnalysisResult, analyze, batch, run, save_results  # noqa: E402
from .porosity import (density_porosity, local_thickness, percolation_through_thickness,  # noqa: E402
                       pore_size_distribution, porosity_metrics, porosity_profiles, tablet_geometry)
from .segment import (Segmentation, SegmentationError, ThresholdResult, compute_threshold,  # noqa: E402
                      segment_tablet, threshold_sensitivity)
from .streams import StreamNetwork, extract_streams, save_streams  # noqa: E402
from .synthetic import Phantom, make_tablet_phantom  # noqa: E402


def extract_network(*args, **kwargs):
    """See :func:`tabpore.network.extract_network` (imports PoreSpy on first use)."""
    from .network import extract_network as _extract

    return _extract(*args, **kwargs)


__all__ = [
    "Config", "write_default_config", "VolumeMeta", "load_volume", "probe_voxel_size", "save_tiff_stack",
    "AnalysisResult", "analyze", "batch", "run", "save_results", "density_porosity", "local_thickness",
    "percolation_through_thickness", "pore_size_distribution", "porosity_metrics", "porosity_profiles",
    "tablet_geometry", "Segmentation", "SegmentationError", "ThresholdResult", "compute_threshold",
    "segment_tablet", "threshold_sensitivity", "Phantom", "make_tablet_phantom", "extract_network",
    "VolumeSource", "analyze_lowmem", "StreamNetwork", "extract_streams", "save_streams",
]
