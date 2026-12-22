import numpy as np
import pytest
from scipy import ndimage as ndi
from skimage.morphology import ball as skball

from conftest import ball, cylinder
from tabpore._utils import binary_closing_ball, fill_holes
from tabpore.segment import SegmentationError, compute_threshold, segment_tablet, threshold_sensitivity


@pytest.mark.parametrize("r", [1, 2, 3, 5])
def test_edt_closing_equals_structuring_element_closing(r):
    rng = np.random.default_rng(r)
    mask = ndi.binary_dilation(rng.random((30, 31, 32)) > 0.985, iterations=1)
    p = r + 2
    ref = ndi.binary_closing(np.pad(mask, p), structure=skball(r))[p:-p, p:-p, p:-p]
    assert np.array_equal(binary_closing_ball(mask, r), ref)


def test_fill_holes_matches_scipy():
    rng = np.random.default_rng(0)
    mask = rng.random((25, 26, 27)) > 0.45
    assert np.array_equal(fill_holes(mask), ndi.binary_fill_holes(mask))


def _bimodal(n=200_000, a=100.0, b=200.0, sd=5.0, frac=0.6, seed=0):
    rng = np.random.default_rng(seed)
    k = int(n * frac)
    v = np.concatenate([rng.normal(a, sd, k), rng.normal(b, sd, n - k)])
    return v.reshape(1, 1, -1).astype(np.float32)


def test_thresholds_on_bimodal_data():
    v = _bimodal()
    otsu = compute_threshold(v, "otsu")
    # any value in the empty gap separates the classes equally well (Otsu's criterion is flat there)
    assert 100 + 3 * 5 < otsu.value < 200 - 3 * 5
    assert otsu.air_peak == pytest.approx(100, abs=3) and otsu.solid_peak == pytest.approx(200, abs=3)
    assert otsu.noise_sigma == pytest.approx(5.0, rel=0.1)
    assert otsu.cnr == pytest.approx(20, rel=0.15)
    assert compute_threshold(v, "iso50").value == pytest.approx(150, abs=3)
    assert compute_threshold(v, "manual", value=123).value == 123
    with pytest.raises(ValueError):
        compute_threshold(v, "manual")


def test_multiotsu_picks_air_solid_threshold():
    rng = np.random.default_rng(1)
    v = np.concatenate([rng.normal(50, 4, 60000), rng.normal(120, 4, 30000), rng.normal(200, 4, 10000)])
    thr = compute_threshold(v.reshape(1, 1, -1), "multiotsu", classes=3)
    assert len(thr.thresholds) == 2 and 50 < thr.value < 120


def test_constant_volume_raises():
    with pytest.raises(SegmentationError):
        compute_threshold(np.ones((5, 5, 5)))


def _masked_scan(seed=2):
    """Air far from 0 inside the reconstruction circle, 0 outside it, a dense disc in the middle."""
    rng = np.random.default_rng(seed)
    Z, Y, X = 20, 96, 96
    yy, xx = np.ogrid[:Y, :X]
    r = np.sqrt((yy - 47.5) ** 2 + (xx - 47.5) ** 2)
    vol = rng.normal(2500, 60, (Z, Y, X)).astype(np.float32)
    vol[:, r < 20] = rng.normal(3500, 60, (Z, int((r < 20).sum())))
    vol[:, r > 47.5] = 0.0
    return vol


def test_reconstruction_circle_mask_detected_and_ignored():
    from tabpore.segment import detect_circle_mask

    vol = _masked_scan()
    assert detect_circle_mask(vol) == 0.0
    thr = compute_threshold(vol)
    assert thr.ignore_value == 0.0 and any("reconstruction circle" in n for n in thr.notes)
    assert 2700 < thr.value < 3300
    # without the mask handling, the spike at 0 drags Otsu below the air peak
    s = vol.ravel()
    from skimage.filters import threshold_otsu
    assert threshold_otsu(s) < 2500
    # explicit value gives the same result
    assert compute_threshold(vol, ignore_value=0).value == pytest.approx(thr.value)


def test_no_mask_detected_on_noise_free_air(tiny_phantom):
    from tabpore.segment import detect_circle_mask

    vol = np.full((10, 64, 64), 7000, np.uint16)
    vol[:, 20:40, 20:40] = 30000
    assert detect_circle_mask(vol) is None
    assert detect_circle_mask(tiny_phantom.volume) is None


def test_segment_tablet_finds_envelope_and_pores():
    shape = (60, 70, 70)
    env = cylinder(shape, (30, 35, 35), 25, 15)
    closed = ball(shape, (30, 35, 35), 6)
    opened = ball(shape, (15, 35, 35), 4)  # centred on the top face: half inside
    pores_true = (closed | opened) & env
    vol = np.where(env & ~pores_true, 1.0, 0.0).astype(np.float32)
    seg = segment_tablet(vol, 0.5, closing_radius_vox=5, min_pore_voxels=0)
    assert abs(int(seg.envelope.sum()) - int(env.sum())) / env.sum() < 0.005
    assert (closed & seg.pores).sum() == closed.sum()  # internal pore: every voxel
    assert not seg.warnings
    # A closing sags into a surface pit (by ~a^2/2r for pit radius a, ball radius r), so the
    # pit's mouth counts as outside; a larger radius takes in more of the pit, never its top layer.
    pit = opened & env
    found5 = (pit & seg.pores).sum() / pit.sum()
    seg10 = segment_tablet(vol, 0.5, closing_radius_vox=10, min_pore_voxels=0)
    found10 = (pit & seg10.pores).sum() / pit.sum()
    assert 0.3 < found5 < found10 < 1.0 and found10 > 0.6


def test_full_mode_and_small_pore_removal():
    vol = np.ones((20, 20, 20), np.float32)
    vol[5, 5, 5] = 0  # one-voxel speck
    vol[10:14, 10:14, 10:14] = 0  # 64-voxel pore
    seg = segment_tablet(vol, 0.5, envelope_mode="full", min_pore_voxels=8)
    assert seg.exterior is None and seg.envelope.all()
    assert seg.pores.sum() == 64 and seg.removed_pore_voxels == 1


def test_threshold_sensitivity_increases_with_shift_towards_solid(small_phantom):
    from tabpore.segment import segment_tablet as seg_fn

    thr = compute_threshold(small_phantom.volume)
    seg = seg_fn(small_phantom.volume, thr.value)
    rows = threshold_sensitivity(small_phantom.volume, seg.envelope, thr)
    phis = [r["porosity_percent"] for r in rows]
    assert phis == sorted(phis) and phis[0] < phis[-1]


def test_sensitivity_step_zero_equals_reported_porosity(small_phantom):
    """Regression: the threshold-sensitivity range must use the same small-pore filter as the headline value."""
    from tabpore.config import Config
    from tabpore.pipeline import analyze
    res = analyze(small_phantom.volume, Config(network=False, psd=False, figures=False, html=False), voxel_size_um=5)
    zero = [r for r in res.sensitivity if r["step_fraction_of_peak_separation"] == 0.0][0]
    assert zero["porosity_percent"] == pytest.approx(res.porosity["total_percent"], abs=1e-9)
    ps = [r["porosity_percent"] for r in res.sensitivity]
    assert ps == sorted(ps)
