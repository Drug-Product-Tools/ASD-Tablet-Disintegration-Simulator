# Data Attribution & License — Example Micro-CT Scan

## Included Sample File

- **File:** `zenodo_8284414_ScanA_25pct_40um_bin4.tif` (7.88 MB, 8-bit DEFLATE-compressed 3D TIFF, `170 × 283 × 286` voxels, isotropic `40 µm` voxel spacing)
- **Purpose:** Ready-to-run real pharmaceutical tablet X-ray micro-CT volume so users can test `tabpore` segmentation and the **ASD Tablet Disintegration Simulator** immediately without downloading the 2.56 GB native-resolution archive.

## Required Attribution (CC BY 4.0)

This sample file is adapted from the open-access micro-CT dataset deposited on Zenodo under the **Creative Commons Attribution 4.0 International (CC BY 4.0)** license:

- **Dataset Citation:**
  Katsamenis, O. L., Ghanizadeh Tabriz, A., Gonot-Munck, Q., Baudoux, A., Garg, V., Farnish, R., Hui, H.-W., Boersen, N., Roberts, S., Jones, J., & Douroumis, D. (2023). *3D Printing of Personalised Carvedilol Tablets Using Selective Laser Sintering - Underlying Data* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.8284414
- **Accompanying Journal Article:**
  Ghanizadeh Tabriz, A., Gonot-Munck, Q., Baudoux, A., Garg, V., Farnish, R., Katsamenis, O. L., Hui, H.-W., Boersen, N., Roberts, S., Jones, J., & Douroumis, D. (2023). *3D Printing of Personalised Carvedilol Tablets Using Selective Laser Sintering*. *Pharmaceutics*, 15(9), 2230. https://doi.org/10.3390/pharmaceutics15092230
- **Source File in Zenodo Record:** `20230206_XRH_3299_OLK_PHAR08616-DOSF_25.zip` (Scan A, 25% CO₂ laser power, native `10 µm` isotropic voxel size, `789 × 1133 × 1146` voxels, 978 MB uncompressed TIFF).
- **License:** Creative Commons Attribution 4.0 International (CC BY 4.0) — https://creativecommons.org/licenses/by/4.0/

## Statement of Modifications Made

In accordance with CC BY 4.0 Section 3(a)(1)(B), the following modifications were made to the original Zenodo file to produce `zenodo_8284414_ScanA_25pct_40um_bin4.tif`:

1. **Z-cropping:** Removed slices `0–107` (sample-holder region below the tablet, matching `examples/validate_literature.py`).
2. **4× isotropic downsampling:** Block-averaged `4 × 4 × 4` voxels from native `10 µm` to `40 µm` isotropic voxel spacing (`170 × 283 × 286` voxels) and stored `40 µm` resolution metadata.
3. **Lossless TIFF compression:** Re-encoded as an 8-bit `zlib` (DEFLATE)-compressed 3D TIFF to reduce file size from 978 MB to 7.88 MB for GitHub distribution and fast local testing.

No endorsement by the original authors, the μ-VIS X-ray Imaging Centre (University of Southampton), the University of Greenwich, Bristol Myers Squibb, or MDPI is implied.

## Full Native-Resolution Dataset (10 µm)

To run at full native `10 µm` resolution (including Scan A at 25% laser, Scan B at 40%/55% laser, and the authors' Dragonfly reference spreadsheet `SLS-3DP_OLK-CorrectRes.xlsx`), download the original files directly from:

https://doi.org/10.5281/zenodo.8284414
