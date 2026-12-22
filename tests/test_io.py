import numpy as np
import pytest
import tifffile
from PIL import Image

from tabpore.io import list_slice_files, load_volume, probe_voxel_size, read_skyscan_voxel_size, save_tiff_stack

SKYSCAN_LOG = """[System]
Scanner=Skyscan1272
Camera Pixel Size (um)=    7.4
[Acquisition]
Image Pixel Size (um)=    5.000300
[Reconstruction]
Reconstruction Program=NRecon
Pixel Size (um)=4.99994
"""


def test_folder_of_tiffs_natural_order_skips_preview_reads_skyscan_log(tmp_path):
    vol = np.arange(12 * 5 * 6, dtype=np.uint16).reshape(12, 5, 6)
    for i in range(12):  # scan_rec2 must come before scan_rec10
        tifffile.imwrite(tmp_path / f"scan_rec{i}.tif", vol[i])
    tifffile.imwrite(tmp_path / "scan_spr.tif", np.zeros((5, 6), np.uint16))  # preview image
    (tmp_path / "scan_rec.log").write_text(SKYSCAN_LOG)

    out, meta = load_volume(tmp_path)
    assert np.array_equal(out, vol)
    assert meta.voxel_size_um == pytest.approx(4.99994)
    assert "SkyScan" in meta.voxel_size_source
    assert [p.name for p in list_slice_files(tmp_path)][:3] == ["scan_rec0.tif", "scan_rec1.tif", "scan_rec2.tif"]


def test_skyscan_log_falls_back_to_image_pixel_size_and_ignores_camera(tmp_path):
    (tmp_path / "a.log").write_text("Camera Pixel Size (um)=7.4\nImage Pixel Size (um)= 3.2\n")
    assert read_skyscan_voxel_size(tmp_path)[0] == pytest.approx(3.2)


def test_bmp_slices_8bit(tmp_path):
    vol = (np.random.default_rng(0).random((4, 7, 9)) * 255).astype(np.uint8)
    for i, s in enumerate(vol):
        Image.fromarray(s).save(tmp_path / f"slice_{i:04d}.bmp")
    out, _ = load_volume(tmp_path, voxel_size_um=2.0)
    assert out.dtype == np.uint8
    assert np.array_equal(out, vol)


def test_crop_and_bin(tmp_path):
    vol = np.random.default_rng(1).random((8, 10, 12)).astype(np.float32)
    np.save(tmp_path / "v.npy", vol)
    out, meta = load_volume(tmp_path / "v.npy", voxel_size_um=3.0, crop=[1, 7, 2, 10, None, None], bin_factor=2)
    expected = vol[1:7, 2:10, :].reshape(3, 2, 4, 2, 6, 2).mean(axis=(1, 3, 5))
    np.testing.assert_allclose(out, expected, rtol=1e-6)
    assert meta.voxel_size_um == pytest.approx(6.0)
    assert meta.crop == [1, 7, 2, 10, 0, 12]


def test_multipage_tiff_roundtrip_keeps_voxel_size(tmp_path):
    vol = np.random.default_rng(2).integers(0, 60000, (6, 8, 9)).astype(np.uint16)
    save_tiff_stack(tmp_path / "v.tif", vol, voxel_size_um=7.5)
    out, meta = load_volume(tmp_path / "v.tif")
    assert np.array_equal(out, vol)
    assert meta.voxel_size_um == pytest.approx(7.5, rel=1e-4)
    assert probe_voxel_size(tmp_path / "v.tif")[0] == pytest.approx(7.5, rel=1e-4)


def test_mask_saved_as_0_255(tmp_path):
    m = np.zeros((3, 4, 5), bool)
    m[1, 2, 3] = True
    save_tiff_stack(tmp_path / "m.tif", m)
    arr = tifffile.imread(tmp_path / "m.tif")
    assert arr.dtype == np.uint8 and arr.max() == 255 and arr.sum() == 255


def test_metaimage_mhd_and_mha(tmp_path):
    vol = np.random.default_rng(3).integers(0, 1000, (5, 6, 7)).astype(np.int16)
    vol.astype("<i2").tofile(tmp_path / "v.raw")
    (tmp_path / "v.mhd").write_text(
        "ObjectType = Image\nNDims = 3\nDimSize = 7 6 5\nElementType = MET_SHORT\n"
        "ElementSpacing = 0.005 0.005 0.005\nBinaryDataByteOrderMSB = False\nElementDataFile = v.raw\n")
    out, meta = load_volume(tmp_path / "v.mhd")
    assert np.array_equal(out, vol)
    assert meta.voxel_size_um == pytest.approx(5.0)  # 0.005 read as mm

    header = ("ObjectType = Image\nNDims = 3\nDimSize = 7 6 5\nElementType = MET_SHORT\n"
              "ElementSpacing = 5 5 5\nBinaryDataByteOrderMSB = True\nElementDataFile = LOCAL\n").encode()
    (tmp_path / "v.mha").write_bytes(header + vol.astype(">i2").tobytes())
    out, meta = load_volume(tmp_path / "v.mha")
    assert np.array_equal(out, vol)
    assert out.dtype.isnative
    assert meta.voxel_size_um == pytest.approx(5.0)  # 5 read as µm


def test_raw_volume_and_size_check(tmp_path):
    vol = np.random.default_rng(4).random((4, 5, 6)).astype(np.float32)
    (tmp_path / "v.raw").write_bytes(b"\0" * 16 + vol.tobytes())
    out, _ = load_volume(tmp_path / "v.raw", raw_shape=(4, 5, 6), raw_dtype="float32", raw_header_bytes=16)
    np.testing.assert_array_equal(out, vol)
    with pytest.raises(ValueError, match="needs"):
        load_volume(tmp_path / "v.raw", raw_shape=(40, 5, 6), raw_dtype="float32")
    with pytest.raises(ValueError, match="raw-shape"):
        load_volume(tmp_path / "v.raw")
