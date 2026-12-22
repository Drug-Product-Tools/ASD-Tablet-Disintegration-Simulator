import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage as ndi

import tabpore as tp

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_openpnm_permeability_example(tmp_path):
    pytest.importorskip("openpnm")
    import porespy as ps

    sys.path.insert(0, str(EXAMPLES))
    from openpnm_permeability import permeability

    im = ps.generators.blobs(shape=[64, 64, 64], porosity=0.35, blobiness=1.2, seed=4)
    grey = ndi.gaussian_filter(np.where(im, 0.12, 0.55).astype(np.float32), 0.8)
    vol = (np.clip(grey, 0, 1) * 65535).astype(np.uint16)
    res = tp.analyze(vol, tp.Config(envelope_mode="full", psd=False, figures=False, network_method="snow"),
                     voxel_size_um=5.0)
    tp.save_results(res, tmp_path, sample="roi")
    r = permeability(tmp_path)
    assert r["spanning_clusters"] >= 1
    assert 1e-15 < r["permeability_m2"] < 1e-10
